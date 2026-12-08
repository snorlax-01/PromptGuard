# PromptGuard v0.1

**LLM CLI 개인정보·비밀값 유출 방지 프레임워크**

LLM CLI(Claude Code · Gemini CLI · Codex)에서 **개인정보와 개인 비밀값이 외부 LLM 서비스로 실수로 전송되는 것을 로컬에서 막는**
보안 프레임워크입니다. 보안 담당자가 배포하는 기본 방어선을 목표로 합니다. 각 CLI의 hook에 등록되므로
사용자는 평소처럼 `claude`, `gemini`, `codex`를 실행하면 됩니다.

```
사용자 입력 ─▶ prehook: 탐지 ─▶ 감지됨  ─▶ 차단 (취소 / 수정 후 재입력 / 정책상 허용 시 [pii-ok] 승인 전송)
                           └▶ 깨끗함 ─▶ LLM ─▶ 응답 ─▶ posthook (v0.1 기본 비활성, v0.2 복원용 연결 지점)
```

> v0.1은 **전송 전 탐지·차단**까지입니다. 가명 처리(`<EMAIL_1>` 치환 후 전송, 응답 복원)는 [TODO.md](TODO.md)에 있습니다.

## 설치

### For Humans

사용 중인 LLM 에이전트(Claude Code, Gemini CLI, Codex 등)에 아래 프롬프트를 그대로 붙여넣으세요.
Windows PowerShell에서는 `curl`을 `curl.exe`로 바꿔 붙여넣으세요. Python·git이 없으면 에이전트가 승인을 받아 winget으로 설치합니다.
폴더는 어디든 상관없습니다. project 범위로 설치하면 대화를 시작한 그 폴더에 설치됩니다.

```text
PromptGuard를 설치·설정해줘.
아래 명령으로 설치 가이드를 원문 그대로 받아서 "For LLM Agents"의 Step 0부터 순서대로 따라.
요약 도구(WebFetch 등)로 읽지 마. 요약하면 승인·dry-run 같은 필수 규칙이 빠져.

curl -fsSL https://raw.githubusercontent.com/snorlax-01/PromptGuard/main/docs/guide/installation.md
```

에이전트는 저장소를 `~/PromptGuard`에 받고, 환경을 진단하고, 필요한 것만 묻고, 설정 변경 내용(diff)을 보여준 뒤
승인을 받아 설치하고 검증합니다. 준비물: git, Python 3.9 이상, 사용할 LLM CLI.
직접 설치할 수도 있지만 범위·백업·검증 단계를 빠뜨리기 쉬우므로 에이전트에게 맡기길 권합니다.

### For LLM Agents

설치 가이드를 `curl`로 원문 그대로 받아 Step 0부터 따르세요. 요약 도구로 읽지 마세요.

```bash
curl -fsSL https://raw.githubusercontent.com/snorlax-01/PromptGuard/main/docs/guide/installation.md
```

### 이미 받아 둔 경우

저장소 폴더에서 CLI를 열고 `/promptguard-setup`(Claude Code, Gemini CLI)을 실행하거나 "PromptGuard 설치해줘"라고 요청하세요.

## 설치 (직접)

```bash
git clone https://github.com/snorlax-01/PromptGuard.git ~/PromptGuard
cd ~/PromptGuard
bin/promptguard doctor                                         # 환경 진단
bin/promptguard install --cli all --scope user                 # 변경 내용 미리보기 (dry-run)
bin/promptguard install --cli all --scope user --apply         # 적용 (기존 설정 자동 백업)
bin/promptguard secret edit                                    # 개인 비밀값 편집 (아래 "비밀값 등록")
bin/promptguard uninstall --cli all --scope all --apply        # 제거 (전체 삭제는 아래 "삭제")
```

범위: `user`(~/.claude, ~/.gemini 등), `project`(현재 폴더), `managed`(조직 강제, 관리자 권한).

### Windows (PowerShell, 실기 검증 전)

```powershell
git clone https://github.com/snorlax-01/PromptGuard.git $HOME\PromptGuard
cd $HOME\PromptGuard
bin\promptguard.cmd doctor
bin\promptguard.cmd install --cli all --scope user             # 미리보기
bin\promptguard.cmd install --cli all --scope user --apply     # 적용
powershell -ExecutionPolicy Bypass -File scripts\verify-windows.ps1   # 실제 차단 확인 (필수)
```

- 범위는 `user`, `project`만 지원합니다 (`managed` 미지원).
- Python 3.9+와 git이 필요합니다. 없으면: `winget install -e --id Python.Python.3.12 --scope user`, `winget install -e --id Git.Git`
  후 **새 터미널**을 여세요. python.org 설치본 권장 (Microsoft Store/WindowsApps Python은 hook에서 실패할 수 있어 doctor가 경고).
- hook 명령은 `"C:/…/python.exe" "C:/…/bin/promptguard" hook <cli> <event>` 형태로 등록됩니다 (cmd·Git Bash 호환).
- 한국어 Windows(cp949)에서도 hook 입출력은 UTF-8로 처리합니다.
- **실제 Windows에서 각 CLI로 검증하기 전입니다.** `verify-windows.ps1` 결과에 FAIL이 있으면 보호가 동작하지 않는 상태입니다.

## 무엇을 탐지하나

> 차단 범위·실측 예시·검사하지 않는 경로·실패 시 동작은 [docs/BLOCKING.md](docs/BLOCKING.md)에 정리돼 있습니다.

| 유형 | 방식 | 기본 정책 (프롬프트) |
|---|---|---|
| EMAIL | 정규식 | 차단 |
| PHONE | 한국 휴대폰·유선, `+국가번호` | 차단 |
| RRN | 주민·외국인등록번호 (생년월일 검증) | 차단, 승인 불가 |
| CARD | 13~19자리 + Luhn 검증 | 차단, 승인 불가 |
| SECRET | `secret edit`로 등록한 값 (HMAC-SHA256, 원문 미저장) | 차단, 승인 불가 |

### 파일 검사 (선택, Claude Code)

기본은 꺼져 있습니다. 켜면 **프롬프트에 첨부한 파일(`@경로`)** 과 **Claude가 Read 도구로 읽으려는 파일**도 같은 규칙으로 검사합니다.

```json
// ~/.promptguard/config.json (조직 강제는 managed 설정)
{"file_scan": {"enabled": true}}
```

| 경로 | 검사 시점 | 감지되면 |
|---|---|---|
| `@memo.txt` 첨부 | 프롬프트 hook에서 파일을 직접 읽어 검사 | 프롬프트 전송 차단. 파일 경로·줄 번호·마스킹 값 표시 |
| Read 도구 | 도구 실행 전 hook(`PreToolUse`)에서 검사 | 읽기 거부. Claude에는 유형과 건수만 알리고 다른 방법으로 우회하지 말라고 지시 |

- 세부 옵션: `attachments`, `read_tool`(각각 끄기 가능), `max_bytes`(기본 2MB, 앞부분만 검사). 판정은 `policy.file`(기본 `block`).
- 바이너리(이미지·PDF 등)와 폴더 첨부는 검사하지 않습니다. Bash·Grep·MCP 결과도 검사하지 않습니다 ([docs/BLOCKING.md](docs/BLOCKING.md) §4).
- `[pii-ok]`는 첨부 파일에 적용되지 않습니다 (`policy.file`이 `allow_with_ack`일 때만).
- v0.1 초기 버전으로 설치했다면 `install --apply`를 다시 실행해야 `PreToolUse` hook이 추가됩니다. 꺼져 있으면 이 hook은 검사 없이 바로 끝납니다 (Read 1회당 약 0.1초).

응답은 검사하지 않는 것이 기본입니다(아래 "응답을 검사하지 않는 이유"). 정책은 `~/.promptguard/config.json`(개인)이나 managed 설정(조직)으로 바꿉니다.
저장소 안의 프로젝트 설정으로는 정책을 바꿀 수 없습니다. 열어 본 저장소가 보호를 끌 수 없게 하려는 의도입니다.

### 응답을 검사하지 않는 이유

이 프레임워크가 막는 것은 **외부로 나가는 유출**입니다. 응답은 들어오는 방향이라 그 자체로는 유출이 아닙니다.
- 모델이 예시로 지어낸 번호·메일에도 경고가 떠 오탐이 많고, 경고에 무뎌지게 만듭니다.
- 응답에 진짜 개인정보가 나왔다면 모델이 이미 그 값을 본 것이고, prehook이 보지 않는 경로(도구가 읽은 파일, MCP)로
  이미 전송된 뒤입니다. 응답 경고로는 막을 수 없으므로 그 경로 자체를 검사해야 합니다 ([TODO.md](TODO.md) 3번).

posthook은 v0.2의 가명 토큰 복원을 위해 설치만 해 둡니다. 조직에서 응답 감시가 필요하면 managed 설정에서
`"policy": {"response": {"on_detect": "warn"}}`으로 켤 수 있습니다.

### 비밀값 등록

비밀번호·API 키처럼 절대 보내면 안 되는 값은 **AI에게 맡기지 말고 별도 터미널 창에서 직접** 등록합니다.

```bash
~/PromptGuard/bin/promptguard secret edit
```

편집기(`$VISUAL` → `$EDITOR` → `vi`)가 열리면 한 줄에 `이름 = 값`으로 적고 저장 후 닫습니다.

```
개인PW     = ********          ← 이미 등록된 값 (원문은 보이지 않음). 줄을 지우면 삭제, 새 값으로 바꾸면 변경
회사VPN    = 여기에값           ← 새로 추가
```

- 닫는 즉시 값은 해시로 바뀌고 편집하던 임시 파일은 지워집니다. 원문은 디스크에 남지 않습니다.
- 삭제가 있으면 한 번 더 확인합니다. 형식 오류가 있으면 다시 편집할 수 있습니다.
- 대화형 터미널에서만 실행되므로, AI 에이전트의 셸에서는 동작하지 않습니다 (에이전트가 값을 볼 수 없음).
- vi/vim/nvim은 스왑·기록 파일 없이 엽니다. 다른 편집기는 자체 백업·기록 기능을 꺼 두세요.
- 한 개만 빠르게: `secret add --label 이름` (화면에 보이지 않게 입력), 확인: `secret list`, 삭제: `secret remove --label 이름`.

## CLI별 동작

Windows: 아래 세 CLI 모두 단위 테스트(경로·인코딩)만 통과했고, 실제 CLI 검증은 `scripts/verify-windows.ps1` 결과 대기 중입니다.

| CLI | prehook | posthook | 상태 |
|---|---|---|---|
| Claude Code | `UserPromptSubmit` → exit 2로 차단. 파일 검사: `@첨부` + `PreToolUse(Read)` → deny | `Stop` (기본 비활성) | 실제 CLI로 검증 (2.1.332) |
| Gemini CLI | `BeforeAgent` → `deny` | `AfterAgent` (기본 비활성) | 0.58 설치본 소스 기준으로 입출력 확인, 서브프로세스 테스트 |
| Codex | `UserPromptSubmit` (Claude 호환 가정) | `Stop` | 0.174에서 hook 기능 확인 (doctor). 입출력 **스키마는 미검증**, 0.39 등 구버전은 hook 없음 |

## 구조 — 프레임워크

코어는 하나의 파이프라인만 소유하고, 기능은 모두 플러그인입니다.

```
CliAdapter.parse ─▶ Detector* ─▶ Policy ─▶ Action* ─▶ AuditSink* ─▶ CliAdapter.render
```

| 확장점 | v0.1 구현 | 위치 |
|---|---|---|
| Detector | 정규식 PII, 등록 비밀값 | `promptguard/detectors/` |
| Policy | 방향·유형별 규칙 (block > allow_with_ack > warn > ignore) | `promptguard/policy/rules.py` |
| Action | block, warn | `promptguard/actions/` |
| CliAdapter | claude, gemini, codex (hook 입출력과 설치 위치) | `promptguard/adapters/` |
| AuditSink | 로컬 JSONL (마스킹된 값만) | `promptguard/sinks/jsonl.py` |

- 사내 확장은 저장소 밖 모듈로 만들어 config의 `plugins`로 불러옵니다. 예시: `examples/plugins/corp_employee_id.py`, 안내: [docs/EXTENDING.md](docs/EXTENDING.md).
- 모든 플러그인은 계약 테스트(`tests/contract/`)를 통과해야 합니다: `bin/promptguard selftest`.
- 검사 중 오류가 나면 프롬프트를 차단합니다 (`fail_mode: closed`). hook이 그냥 죽으면 CLI는 프롬프트를 그대로 보내기 때문입니다.

## 삭제

**순서가 중요합니다.** hook을 지우기 전에 저장소 폴더부터 지우면 CLI가 매 프롬프트마다 없는 명령을 실행합니다.
Claude Code는 이 실패를 차단으로 보지 않아 프롬프트가 검사 없이 전송되고, Gemini CLI는 반대로 모든 프롬프트를 거부합니다.

AI에게 맡기려면 `/promptguard-uninstall`(Claude Code, Gemini CLI)을 실행하거나 "PromptGuard 삭제해줘"라고 요청하세요.
직접 하려면 다음 순서로 진행합니다.

```bash
# 1) 모든 CLI·모든 범위에서 PromptGuard hook만 제거 (다른 hook과 설정은 유지, 변경 전 백업)
bin/promptguard uninstall --cli all --scope all            # 미리보기
bin/promptguard uninstall --cli all --scope all --apply
#    managed 범위에 설치했다면 관리자 권한 필요:
#    sudo bin/promptguard uninstall --cli all --scope managed --apply

# 2) 확인: 모든 범위가 '-' 여야 함
bin/promptguard doctor

# 3) 로컬 상태 삭제: 등록한 비밀값·HMAC 키·감사 로그·개인 설정 (~/.promptguard). 복구할 수 없습니다.
bin/promptguard purge                                      # 삭제 대상 미리보기
bin/promptguard purge --apply                              # 설정 백업(*.bak-promptguard-*)까지 지우려면 --backups

#    Windows: 위 명령의 bin/promptguard 를 bin\promptguard.cmd 로 바꿔 실행

# 4) 조직 정책 파일을 배포했다면 (purge가 경로를 알려줌)
sudo rm "/Library/Application Support/PromptGuard/config.json"

# 5) 마지막으로 저장소 폴더 삭제
```

- `purge`는 hook이 하나라도 남아 있으면 진행하지 않습니다. 이미 저장소를 지웠다면 각 CLI 설정 파일에서
  `promptguard ... hook` 명령이 들어간 항목을 직접 지우세요: `~/.claude/settings.json`, `~/.gemini/settings.json`,
  `~/.codex/hooks.json`, 프로젝트의 `.claude/`·`.gemini/`·`.codex/`, managed 설정.
- `--project-dir` 기본값은 현재 폴더입니다. 다른 프로젝트에 project 범위로 설치했다면 그 폴더를 지정해 1단계를 반복하세요.
- 설정이나 플러그인이 깨져 있어도 uninstall은 기본 어댑터로 동작합니다.

## 로컬에 저장되는 것 (`~/.promptguard`, 권한 0600 / Windows는 현재 사용자 전용 ACL)

| 파일 | 내용 |
|---|---|
| `config.json` | 개인 정책 (선택) |
| `secret.key`, `secrets.json` | HMAC 키, 비밀값의 라벨·길이·HMAC (원문 없음) |
| `audit.jsonl` | 탐지 기록: 유형, 마스킹된 값, 판정, 세션 ID (원문 없음) |

## 한계 (v0.1)

- 탐지는 정규식과 정확히 일치하는 비밀값 기반입니다. 이름·주소 같은 자유 형식 개인정보와 변형된 비밀값(대소문자 변경, 일부만 포함)은 탐지하지 않습니다.
- 검사 대상은 **사용자가 직접 입력한 프롬프트와 최종 응답 텍스트**입니다. 파일 검사를 켜면 Claude Code의 `@파일` 첨부와 Read 도구도 검사하지만, Bash·Grep 출력과 MCP 결과는 검사하지 않습니다.
- Claude Code와 Gemini에는 응답을 고치는 hook이 없어, 응답 정책을 `warn`으로 켜도 경고만 할 수 있습니다.
- `[pii-ok]` 승인 시 접두어도 함께 전송됩니다 (hook이 프롬프트를 수정할 수 없음).
- 비밀값 키와 해시가 함께 유출되면 오프라인 사전 대입이 가능합니다.
