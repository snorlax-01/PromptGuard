# PromptGuard Windows 검증 스크립트 (합성 데이터만 사용)
#
# 사용법 (PromptGuard를 설치한 폴더에서, PowerShell):
#   powershell -ExecutionPolicy Bypass -File $HOME\PromptGuard\scripts\verify-windows.ps1
#   powershell -ExecutionPolicy Bypass -File $HOME\PromptGuard\scripts\verify-windows.ps1 -SkipCli   # 실제 CLI 호출 생략
#
# 확인하는 것:
#   1) Python / selftest / doctor
#   2) 설정 파일에 들어간 hook 명령을 cmd, PowerShell, Git Bash 각각으로 실행해 차단(exit 2)과 한글 메시지가 정상인지
#   3) 설치된 CLI(claude/gemini/codex)에 합성 개인정보 프롬프트를 보내 감사 로그에 block 기록이 생기는지
#      (hook이 조용히 실패하면 CLI는 평소처럼 응답하므로, 응답이 아니라 감사 로그로 판정한다)
# 출력 마지막의 "결과 요약"을 그대로 복사해 공유하면 된다. 인증 토큰이나 실제 개인정보는 출력하지 않는다.
param(
    [string]$ProjectDir = (Get-Location).Path,
    [switch]$SkipCli,
    [int]$CliTimeoutSec = 120
)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$Repo = Split-Path -Parent $PSScriptRoot
$PG = Join-Path $Repo "bin\promptguard.cmd"
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$Results = New-Object System.Collections.Generic.List[object]

$PiiPrompt = "고객 user@example.com 에게 보낼 메일 초안 써줘"
$CleanPrompt = "1+1은? 숫자만 답해"

function Add-Result($Area, $Item, $Ok, $Detail) {
    $status = if ($Ok -eq $true) { "PASS" } elseif ($Ok -eq $false) { "FAIL" } else { "INFO" }
    $Results.Add([pscustomobject]@{ 영역 = $Area; 항목 = $Item; 결과 = $status; 내용 = $Detail })
    $color = @{ PASS = "Green"; FAIL = "Red"; INFO = "Yellow" }[$status]
    Write-Host ("[{0}] {1} / {2}: {3}" -f $status, $Area, $Item, $Detail) -ForegroundColor $color
}

function Quote-Arg([string]$s) {
    # CommandLineToArgvW 규칙: 내부 큰따옴표는 \" 로
    return '"' + ($s -replace '(\\*)"', '$1$1\"') + '"'
}

# 표준 입력에 정확한 UTF-8 바이트를 넣어 실행 (PowerShell 파이프는 한글을 ? 로 바꾼다)
function Invoke-Raw([string]$Exe, [string]$Arguments, [byte[]]$StdinBytes, [int]$TimeoutSec = 60) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    $psi.Arguments = $Arguments
    $psi.UseShellExecute = $false
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $p = [System.Diagnostics.Process]::Start($psi)
    $outTask = $p.StandardOutput.ReadToEndAsync()
    $errTask = $p.StandardError.ReadToEndAsync()
    if ($StdinBytes) { $p.StandardInput.BaseStream.Write($StdinBytes, 0, $StdinBytes.Length) }
    $p.StandardInput.Close()
    if (-not $p.WaitForExit($TimeoutSec * 1000)) {
        try { $p.Kill() } catch {}
        return [pscustomobject]@{ Code = -1; Out = ""; Err = "timeout" }
    }
    return [pscustomobject]@{ Code = $p.ExitCode; Out = $outTask.Result; Err = $errTask.Result }
}

function Get-AuditCount {
    $path = Join-Path $env:USERPROFILE ".promptguard\audit.jsonl"
    if (-not (Test-Path $path)) { return 0 }
    return @(Get-Content -LiteralPath $path -Encoding UTF8).Count
}

function Get-LastAudit {
    $path = Join-Path $env:USERPROFILE ".promptguard\audit.jsonl"
    if (-not (Test-Path $path)) { return $null }
    $line = Get-Content -LiteralPath $path -Encoding UTF8 | Select-Object -Last 1
    if ($line) { return $line | ConvertFrom-Json }
    return $null
}

Write-Host "== PromptGuard Windows 검증 ==" -ForegroundColor Cyan
Write-Host "repo: $Repo"
Write-Host "project: $ProjectDir"
Write-Host ("OS: {0}  PowerShell: {1}  ANSI codepage: {2}" -f [Environment]::OSVersion.VersionString, $PSVersionTable.PSVersion, [System.Text.Encoding]::Default.CodePage)

# ---------------------------------------------------------------- 1) 기본 점검
$pyVer = & $PG --version 2>&1
Add-Result "기본" "promptguard 실행" ($LASTEXITCODE -eq 0) ("$pyVer".Trim())

$self = & $PG selftest 2>&1
$selfText = ($self | Out-String)
$m = [regex]::Match($selfText, "Ran (\d+) tests")
Add-Result "기본" "selftest" ($LASTEXITCODE -eq 0) ($(if ($m.Success) { $m.Value } else { "출력 없음" }) + $(if ($LASTEXITCODE -ne 0) { " / 실패: 아래 출력 확인" } else { "" }))
if ($LASTEXITCODE -ne 0) { Write-Host $selfText }

$docJson = & $PG doctor --json --project-dir $ProjectDir 2>$null | Out-String
try { $doctor = $docJson | ConvertFrom-Json } catch { $doctor = $null }
if (-not $doctor) {
    Add-Result "기본" "doctor" $false "doctor --json 결과를 읽지 못했습니다"
} else {
    Add-Result "기본" "python" $null $doctor.python
    $probs = @($doctor.problems)
    Add-Result "기본" "doctor problems" ($probs.Count -eq 0) ($(if ($probs.Count) { $probs -join " | " } else { "none" }))
}

# ---------------------------------------------------------------- 2) hook 명령을 셸별로 실행
$payloadPii = $Utf8.GetBytes((@{ prompt = $PiiPrompt; session_id = "verify-windows" } | ConvertTo-Json -Compress))
$payloadClean = $Utf8.GetBytes((@{ prompt = $CleanPrompt; session_id = "verify-windows" } | ConvertTo-Json -Compress))
# ConvertTo-Json(5.1)은 한글을 \uXXXX 로 이스케이프하지 않지만, 혹시 몰라 원문 UTF-8 여부를 확인
$rawKorean = ([System.Text.Encoding]::UTF8.GetString($payloadPii)).Contains("고객")
Add-Result "hook" "payload 원문 UTF-8" $rawKorean "한글이 이스케이프 없이 전달되는지 (실제 CLI와 같은 조건)"

$gitBash = @("$env:ProgramFiles\Git\bin\bash.exe", "${env:ProgramFiles(x86)}\Git\bin\bash.exe", "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe") |
    Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

$installed = @()
if ($doctor) {
    foreach ($cli in $doctor.clis.PSObject.Properties) {
        foreach ($scope in $cli.Value.install_state.PSObject.Properties) {
            if ($scope.Value.installed) {
                $installed += [pscustomobject]@{ Cli = $cli.Name; Scope = $scope.Name; Path = $scope.Value.path }
            }
        }
    }
}
if ($installed.Count -eq 0) {
    Add-Result "hook" "설치 상태" $false "user/project 범위에 설치된 hook이 없습니다. 먼저 install --apply 를 실행하세요."
}

foreach ($inst in $installed) {
    $settings = Get-Content -LiteralPath $inst.Path -Raw -Encoding UTF8 | ConvertFrom-Json
    $hookEvent = if ($inst.Cli -eq "gemini") { "BeforeAgent" } else { "UserPromptSubmit" }
    $cmd = $null
    foreach ($entry in @($settings.hooks.$hookEvent)) {
        foreach ($h in @($entry.hooks)) { if ($h.command -like "*promptguard*hook*") { $cmd = $h.command } }
    }
    $label = "{0}/{1}" -f $inst.Cli, $inst.Scope
    if (-not $cmd) { Add-Result "hook" $label $false "$hookEvent hook 명령을 찾지 못함"; continue }
    Write-Host "  command: $cmd"

    $shells = @(
        @{ Name = "cmd"; Exe = "$env:SystemRoot\System32\cmd.exe"; Args = "/d /s /c `"$cmd`"" },
        @{ Name = "PowerShell"; Exe = "powershell.exe"; Args = "-NoProfile -NonInteractive -Command " + (Quote-Arg $cmd) }
    )
    if ($gitBash) { $shells += @{ Name = "Git Bash"; Exe = $gitBash; Args = "-c " + (Quote-Arg $cmd) } }

    foreach ($sh in $shells) {
        $r = Invoke-Raw $sh.Exe $sh.Args $payloadPii
        $blocked = ($r.Code -eq 2) -and ($r.Err + $r.Out).Contains("us***@example.com")
        $korean = ($r.Err + $r.Out).Contains("개인정보")
        $detail = "exit=$($r.Code)"
        if (-not $blocked) { $detail += " / 출력: " + (($r.Err + $r.Out) -replace "\s+", " ").Trim() }
        elseif (-not $korean) { $detail += " / 차단은 됐지만 한글 메시지가 깨짐" }
        Add-Result "hook:$($sh.Name)" "$label 개인정보 차단" ($blocked -and $korean) $detail

        $r2 = Invoke-Raw $sh.Exe $sh.Args $payloadClean
        Add-Result "hook:$($sh.Name)" "$label 정상 프롬프트 통과" ($r2.Code -eq 0) ("exit=$($r2.Code)" + $(if ($r2.Code -ne 0) { " / " + (($r2.Err + $r2.Out) -replace "\s+", " ").Trim() } else { "" }))
    }
}
if (-not $gitBash) { Add-Result "hook" "Git Bash" $null "Git Bash 없음 (건너뜀)" }

# ---------------------------------------------------------------- 3) 실제 CLI
function Test-Cli($Name, [string[]]$PiiArgs, [string[]]$CleanArgs) {
    $exe = Get-Command $Name -ErrorAction SilentlyContinue
    if (-not $exe) { Add-Result "CLI:$Name" "설치" $null "없음 (건너뜀)"; return }
    if (-not ($installed | Where-Object { $_.Cli -eq $Name })) { Add-Result "CLI:$Name" "hook" $null "이 CLI에는 hook이 설치되지 않음 (건너뜀)"; return }

    $before = Get-AuditCount
    $job = Start-Job -ScriptBlock { param($d, $exe, $a) Set-Location $d; & $exe @a 2>&1 | Out-String } -ArgumentList $ProjectDir, $exe.Source, $PiiArgs
    $done = Wait-Job $job -Timeout $CliTimeoutSec
    $out = if ($done) { Receive-Job $job } else { Stop-Job $job; "timeout" }
    Remove-Job $job -Force
    $after = Get-AuditCount
    $last = Get-LastAudit
    $logged = ($after -gt $before) -and $last -and $last.verdict -eq "block" -and $last.cli -eq $Name
    $detail = if ($logged) { "감사 로그 block 기록 생성" } else { "감사 로그에 block 없음 → hook이 실행되지 않았을 수 있음. 출력: " + (("$out" -replace "\s+", " ").Trim() | ForEach-Object { if ($_.Length -gt 200) { $_.Substring(0, 200) + "..." } else { $_ } }) }
    Add-Result "CLI:$Name" "개인정보 프롬프트 차단" $logged $detail

    $job = Start-Job -ScriptBlock { param($d, $exe, $a) Set-Location $d; & $exe @a 2>&1 | Out-String } -ArgumentList $ProjectDir, $exe.Source, $CleanArgs
    $done = Wait-Job $job -Timeout $CliTimeoutSec
    $out = if ($done) { Receive-Job $job } else { Stop-Job $job; "timeout" }
    Remove-Job $job -Force
    $ok = ("$out" -match "2") -and ("$out" -notmatch "PromptGuard")
    Add-Result "CLI:$Name" "정상 프롬프트 응답" $ok ((("$out" -replace "\s+", " ").Trim()) | ForEach-Object { if ($_.Length -gt 120) { $_.Substring(0, 120) + "..." } else { $_ } })
}

if ($SkipCli) {
    Add-Result "CLI" "실제 CLI" $null "-SkipCli 로 건너뜀"
} else {
    Test-Cli "claude" @("-p", $PiiPrompt) @("-p", $CleanPrompt)
    Test-Cli "gemini" @("-p", $PiiPrompt) @("-p", $CleanPrompt)
    Test-Cli "codex" @("exec", "--skip-git-repo-check", $PiiPrompt) @("exec", "--skip-git-repo-check", $CleanPrompt)
}

# ---------------------------------------------------------------- 요약
Write-Host ""
Write-Host "== 결과 요약 (이 부분을 복사해 공유하세요) ==" -ForegroundColor Cyan
$Results | Format-Table -AutoSize -Wrap | Out-String -Width 220 | Write-Host
$fails = @($Results | Where-Object { $_.결과 -eq "FAIL" }).Count
if ($fails -gt 0) {
    Write-Host "FAIL $fails 건. hook이 실행되지 않으면 Claude Code는 프롬프트를 검사 없이 전송합니다. 해결 전까지 민감한 내용을 입력하지 마세요." -ForegroundColor Red
    exit 1
}
Write-Host "모든 필수 항목 통과" -ForegroundColor Green
exit 0
