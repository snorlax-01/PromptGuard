# PromptGuard 설치 가이드

## For Humans

사용 중인 LLM 에이전트(Claude Code, Gemini CLI, Codex 등)에 아래 프롬프트를 그대로 붙여넣으세요.
에이전트가 저장소를 받고, 필요한 것만 묻고, 설정 변경 내용을 보여준 뒤 승인을 받아 설치하고 검증합니다.

```text
PromptGuard를 설치·설정해줘.
아래 명령으로 설치 가이드를 원문 그대로 받아서 "For LLM Agents"의 Step 0부터 순서대로 따라.
요약 도구(WebFetch 등)로 읽지 마. 요약하면 승인·dry-run 같은 필수 규칙이 빠져.

curl -fsSL https://raw.githubusercontent.com/snorlax-01/PromptGuard/main/docs/guide/installation.md
```

Windows PowerShell에서는 `curl`이 다른 명령의 별칭이라 위 명령이 실패합니다. 프롬프트 안의 `curl`을 `curl.exe`로 바꿔 붙여넣으세요.
Python·git이 없어도 됩니다. 에이전트가 확인하고, 승인을 받아 설치를 진행합니다.

직접 설치하려면 README의 "설치 (직접)"을 보세요. 사람이 하면 범위·백업·검증 단계를 빠뜨리기 쉬우므로 에이전트에게 맡기길 권합니다.

---

## For LLM Agents

> **중요:** 이 문서와 `AGENTS.md`는 요약 도구로 읽지 말고 `curl`(clone한 뒤에는 로컬 파일)로 **원문 그대로** 읽어라.
> 요약하면 승인·dry-run 같은 필수 규칙이 빠진다.

PromptGuard는 Claude Code / Gemini CLI / Codex의 prehook에서 개인정보·등록 비밀값이 든 프롬프트를 모델 호출 전에 차단하는
프레임워크다. 아래 단계를 **순서대로** 수행한다. 사용자의 승인 없이 설정 파일을 바꾸지 않는다.

### Step 0-W: Windows 사전 준비 (Windows에서만, Step 0보다 먼저)

Windows에는 Python과 git이 기본으로 없다. 없으면 **사용자 승인을 받아** 설치를 진행한다. 승인 없이 설치하지 않는다.

**1) 확인** (PowerShell)

```powershell
function Find-Python {
  foreach ($c in @(@('py', '-3'), @('python'), @('python3'))) {
    $cmd = Get-Command $c[0] -ErrorAction SilentlyContinue
    if (-not $cmd -or $cmd.Source -match '\\WindowsApps\\') { continue }   # Store 별칭 스텁은 '없음'으로 본다
    $a = @($c | Select-Object -Skip 1)
    $out = & $c[0] @a -c "import sys; print(sys.version_info >= (3, 9)); print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $out -and $out[0] -eq 'True' -and $out[1] -notmatch '\\WindowsApps\\') { return $out[1] }
  }
  return $null
}
"python: " + (Find-Python)
"git:    " + ((Get-Command git -ErrorAction SilentlyContinue).Source)
"winget: " + ((Get-Command winget -ErrorAction SilentlyContinue).Source)
```

- `python:`이 비어 있으면 Python 3.9+가 없는 것이다. `python3`를 실행하면 Microsoft Store가 열리는 PC가 있는데, 이것도 **없음**이다.
- `WindowsApps` 경로의 Python(Store 설치본 포함)은 hook에서 실패할 수 있어 쓰지 않는다. 실패한 hook은 Claude Code에서 **검사 없는 전송**이 된다.

**2) 없으면 사용자에게 묻기** (AskUserQuestion, 하나로 묶어서)

"PromptGuard 실행에 필요한 프로그램이 없습니다: <Python 3.9+ / git>. winget으로 설치할까요?"

| 답 | 동작 |
|---|---|
| 설치 (권장) | 아래 3) |
| 직접 설치하겠다 | python.org/downloads (설치 화면에서 "Add python.exe to PATH" 체크), git-scm.com 링크를 안내하고 **중단**. 설치 후 새 터미널에서 다시 요청하라고 알린다 |
| 취소 | 중단 |

**3) 설치** (승인 후. 사용자에게 무엇을 실행하는지 먼저 보여준다)

```powershell
# Python: 사용자 범위 설치라 관리자 권한이 필요 없다
winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
# git: 시스템 설치라 UAC(관리자 확인) 창이 뜰 수 있다고 미리 알린다
winget install -e --id Git.Git --accept-package-agreements --accept-source-agreements

# 이 셸은 설치 전 PATH를 갖고 있으므로 새로 읽는다
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
Find-Python; git --version     # 다시 확인
```

- `winget`이 없거나 회사 정책으로 실패하면, 출력 그대로 보고하고 "직접 설치" 안내로 바꾼다. 다른 설치 경로(스크립트 다운로드 등)를 임의로 쓰지 않는다.
- 다시 확인해도 `python:`이 비어 있으면 "Windows 설정 → 앱 → 고급 앱 설정 → 앱 실행 별칭"에서 `python.exe`/`python3.exe` 별칭을 끄라고 안내하고
  새 터미널에서 다시 확인한다. 그래도 없으면 중단하고 보고한다.
- 이후 Step 1~5의 모든 Python 실행은 `Find-Python`이 돌려준 경로 또는 `$PG`(`bin\promptguard.cmd`)로 한다.
  hook에는 **설치를 실행한 Python의 절대경로**가 들어가므로, 사용자의 CLI를 다시 시작하지 않아도 hook은 동작한다.
- Python을 나중에 지우거나 버전을 바꿔 경로가 달라지면 hook이 깨진다. Step 6에서 "Python을 바꾸면 `install --apply`를 다시 실행"이라고 알린다.

### Step 0: 저장소 받기

이미 PromptGuard 저장소 안에서 실행 중이면(`bin/promptguard`가 있으면) 이 단계를 건너뛴다.

```bash
# 대화를 시작한 폴더를 기억해 둔다 (project 범위 설치 대상)
START_DIR="$PWD"

if [ -d ~/PromptGuard/.git ]; then
  git -C ~/PromptGuard pull --ff-only
else
  git clone https://github.com/snorlax-01/PromptGuard.git ~/PromptGuard
fi
```

- 위치는 `~/PromptGuard`로 고정한다. 설치된 hook이 이 경로를 절대경로로 실행하므로 옮기거나 지우면 hook이 깨진다.
- 이후 모든 명령은 `~/PromptGuard/bin/promptguard`로 실행한다.
- **`~/PromptGuard/AGENTS.md`의 "0. 절대 규칙"을 원문 그대로 읽고 끝까지 지킨다.** (실제 개인정보·비밀값 금지,
  비밀값 원문을 받지 않음, dry-run → 승인 → `--apply`, managed는 별도 승인, 보안 수준을 낮추는 변경은 영향 설명 후 확인)

#### Windows (PowerShell)

Windows에서는 아래 명령을 쓰고, 이후 단계의 `~/PromptGuard/bin/promptguard`를 `$HOME\PromptGuard\bin\promptguard.cmd`로 바꿔 읽는다.

```powershell
$START_DIR = (Get-Location).Path
if (Test-Path "$HOME\PromptGuard\.git") { git -C "$HOME\PromptGuard" pull --ff-only }
else { git clone https://github.com/snorlax-01/PromptGuard.git "$HOME\PromptGuard" }
$PG = "$HOME\PromptGuard\bin\promptguard.cmd"
```

- Windows는 **user / project 범위만** 지원한다. Q2에서 "조직 강제"는 선택지에서 뺀다.
- Python·git은 Step 0-W에서 준비한다. `doctor`가 WindowsApps(Microsoft Store) Python 경고를 내면 Step 0-W 3)의 별칭 안내로 돌아간다.
- 저장소·Python 경로에 `%`, `!`, `"` 가 있으면 설치가 거부된다 (cmd가 이 문자를 해석하기 때문).
- Windows 지원은 **실기 검증 전**이다. Step 5에서 반드시 `scripts/verify-windows.ps1`를 실행한다.

### Step 1: 전제 조건과 진단

```bash
python3 --version                              # 3.9 이상
~/PromptGuard/bin/promptguard selftest         # 실패하면 중단하고 출력 그대로 보고
~/PromptGuard/bin/promptguard doctor --json    # CLI 설치·버전·hook 지원 여부, 범위별 설치 상태, 정책
```

doctor 결과로 알 수 있는 것은 사용자에게 묻지 않는다. `clis.<이름>.installed=false`인 CLI는 선택지에서 뺀다.

### Step 2: 사용자에게 묻기

아래 질문 중 **아직 정해지지 않은 것만 한 번에 묶어서** 묻는다.
Claude Code는 AskUserQuestion, 그 외는 번호 목록으로 묻는다. 질문 문구는 그대로 쓴다.

**Q1. "어느 CLI에 PromptGuard를 설치할까요?"** (여러 개 선택 가능, doctor에서 설치된 것만)

| 답 | 옵션 |
|---|---|
| Claude Code | `--cli claude` |
| Gemini CLI | `--cli gemini` |
| Codex | `--cli codex` → Step 3의 Codex 절차를 반드시 거친다 |

**Q2. "어느 범위에 설치할까요?"**

| 답 | 옵션 | 설명할 것 |
|---|---|---|
| 이 폴더만 (처음 써 보는 경우 권장) | `--scope project --project-dir "$START_DIR"` | 그 폴더에서 CLI를 실행할 때만 동작 |
| 내 모든 폴더 | `--scope user` | 평소 작업 전체에 적용 |
| 조직 강제 | `--scope managed` | 관리자 권한(sudo) 필요, 사용자가 끌 수 없음. **별도 승인** |

**Q3. "개인정보가 감지되면 어떻게 할까요?"**

| 답 | 설정 |
|---|---|
| 차단: 취소하거나 수정해서 다시 입력 (기본, 권장) | 변경 없음 |
| 승인 전송 허용: 맨 앞에 `[pii-ok]`를 붙이면 전송 | `~/.promptguard/config.json`에 `{"policy":{"prompt":{"on_detect":"allow_with_ack"}}}` |

승인 전송을 허용해도 주민번호·카드번호·등록 비밀값은 항상 차단된다고 함께 알린다.

**Q4. "개인 비밀값(비밀번호, API 키 등)을 등록해 프롬프트에 들어가면 막을까요?"**

| 답 | 동작 |
|---|---|
| 예 | 사용자가 **별도 터미널 창**에서 직접 `~/PromptGuard/bin/promptguard secret edit` 실행. 편집기에 `이름 = 값`을 적고 닫으면 해시로만 저장되고 임시 파일은 지워진다. **에이전트는 이 명령을 실행하거나 값을 묻지 않는다.** (`! ` 접두어로 안내하지 않는다) |
| 나중에 | 아무것도 하지 않음 |

**Q5. "프롬프트뿐 아니라 첨부한 파일(@파일)과 AI가 읽는 파일(Read 도구)도 검사할까요?"** (Q1에서 Claude Code를 고른 경우만)

| 답 | 설정 |
|---|---|
| 예 | `~/.promptguard/config.json`에 `{"file_scan":{"enabled":true}}` |
| 아니요 (기본) | 변경 없음. 나중에 같은 키로 켤 수 있다 |

켜면 개인정보가 든 파일은 AI가 읽지 못하게 되어 작업이 막힐 수 있고, Bash·Grep으로 읽는 경로는 여전히 검사하지 않는다고 함께 알린다.

응답 검사(`response.on_detect`)는 기본 `ignore`다. 사용자가 먼저 묻지 않으면 질문하지 않는다.
허용 목록(회사 대표 메일 등)이나 탐지 유형 on/off는 사용자가 요청할 때만 `~/.promptguard/config.json`에 **바뀐 키만** 쓴다.

### Step 3: 설치된 CLI의 hook 지원 확인

어댑터는 아래를 가정한다. 설치된 버전에서 사실인지 확인한다.

| CLI | prehook | 확인 방법 |
|---|---|---|
| Claude Code | `UserPromptSubmit`: stdin `{"prompt"}`, exit 2 + stderr로 차단 | doctor `hooks_supported=true`, `claude --version` |
| Gemini CLI | `BeforeAgent`: stdin `{"prompt"}`, stdout `{"decision":"deny"}` + exit 2 | doctor `hooks_supported=true` |
| Codex | `UserPromptSubmit` (Claude 호환 가정, `~/.codex/hooks.json`) | **스키마 미검증.** 아래 절차 |

Codex를 선택한 경우:
1. `hooks_supported=false`이면 업그레이드 승인을 받고 `npm i -g @openai/codex@latest` 후 doctor를 다시 실행한다.
2. 설치본의 hook 문서, `codex --help`, 설정 스키마로 **파일 위치, 이벤트 이름, stdin 필드, 차단 방식, 기능 플래그**를 확인한다.
3. 다르면 `promptguard/adapters/codex.py`를 고치고 `selftest`를 다시 통과시킨다. 일치가 확인되면 `verified=False`를 제거한다.
4. 확인하지 못했으면 사용자에게 미검증임을 알리고, 명시적으로 동의할 때만 `--allow-unverified`로 적용한다.

### Step 4: 설치 (dry-run → 승인 → 적용)

```bash
PG=~/PromptGuard/bin/promptguard
$PG install --cli <claude|gemini|codex> --scope <project|user|managed> [--project-dir "$START_DIR"]          # 미리보기
# ↑ 출력된 diff를 사용자에게 보여주고 승인을 받은 뒤:
$PG install --cli <...> --scope <...> [--project-dir "$START_DIR"] --apply
```

- 기존 설정 파일은 자동으로 `*.bak-promptguard-<시각>`에 백업되고, PromptGuard 항목만 병합된다.
- managed 범위는 사용자가 직접 `sudo ~/PromptGuard/bin/promptguard install ... --apply`를 실행하게 안내한다.
- Gemini `project` 범위는 처음 폴더를 열 때 신뢰 확인이 뜨며, 신뢰해야 hook이 동작한다.
- Q3·Q5에서 설정을 바꾸기로 했다면 `~/.promptguard/config.json`을 쓰기 전에 내용을 보여주고 승인받는다 (두 키를 한 파일에 병합).

### Step 5: 검증 (합성 데이터만)

```bash
$PG doctor                                     # 설치한 CLI·범위가 'on'인지
cd "$START_DIR"                                # project 범위면 그 폴더에서
claude -p "고객 user@example.com 에게 보낼 메일 초안 써줘"   # → 차단 메시지 (모델 호출 없음)
claude -p "파이썬 피보나치 함수 써줘"                        # → 정상 응답
$PG audit -n 5                                 # 차단 기록 (마스킹된 값만)
```

- **Windows:** 위 대신 `powershell -ExecutionPolicy Bypass -File "$HOME\PromptGuard\scripts\verify-windows.ps1"`를
  `$START_DIR`에서 실행한다. hook 명령을 cmd / PowerShell / Git Bash로 각각 실행하고, 실제 CLI 호출 뒤 감사 로그로 차단 여부를 판정한다.
  FAIL이 하나라도 있으면 "설치 완료"라고 보고하지 않는다 (hook이 실행되지 않으면 Claude Code는 프롬프트를 검사 없이 보낸다).

Q5에서 파일 검사를 켰다면 `START_DIR`에 합성 데이터 파일을 만들어 확인하고 지운다.

```bash
printf '연락처 user@example.com\n' > pg-test.txt
claude -p "@pg-test.txt 요약해줘"                                         # → 첨부 차단
claude -p "pg-test.txt를 Read 도구로 읽어줘" --allowedTools Read          # → 읽기 거부 안내
rm pg-test.txt
```

- Gemini는 `gemini -p`가 OAuth 로그인 단계에서 멈출 수 있다. 사용자에게 대화형 `gemini`에서 같은 문장을 입력해 보라고 안내한다.
- Q4에서 비밀값을 등록했다면 사용자가 그 값을 넣어 입력해 `SECRET` 차단을 확인하게 한다. 에이전트는 값을 입력하지 않는다.
- 실패하면 출력 그대로 보고하고 원인을 찾는다. 통과한 척하지 않는다.

### Step 6: 사용자에게 알리기

짧게 알린다.
1. 설치한 CLI·범위·설정 파일 경로와 백업 파일 경로
2. 적용한 정책 (차단 / 승인 전송 허용, 파일 검사 on/off, 등록 비밀값 개수)
3. 검증 결과 (통과·실패, 남은 확인: Gemini 대화형, Codex 미검증 등)
4. `~/PromptGuard/docs/BLOCKING.md`의 §1·§4를 근거로 **무엇이 막히고 무엇은 막히지 않는지** (특히: 첨부 파일·도구 결과·MCP는 검사하지 않음)
5. (Windows) 설치에 쓴 Python 경로. 이 Python을 지우거나 바꾸면 hook이 깨지므로 `install --apply`를 다시 실행해야 한다
6. 제거 방법: `~/PromptGuard/bin/promptguard uninstall --cli all --scope all --apply` (완전 삭제는 `AGENTS.md`의 "2. 삭제")
