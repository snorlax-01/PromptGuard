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

## 설치 (AI에게 맡기기)

에이전트가 [AGENTS.md](AGENTS.md) 플레이북에 따라 환경을 진단하고, 필요한 것만 묻고,
설정 변경 내용(diff)을 보여준 뒤 승인을 받아 설치하고 검증합니다. 준비물: git, Python 3.9 이상, 사용할 LLM CLI.

### clone부터 AI에게 맡기기 (프롬프트 복사)

아무 폴더에서나 `claude`, `gemini`, `codex` 중 하나를 열고 아래 프롬프트를 그대로 붙여넣으세요.
AI가 저장소를 받고, 설치 플레이북을 읽고, 그 절차대로 설치를 진행합니다.

```text
PromptGuard(https://github.com/musangk/PromptGuard)를 clone해서 설치해줘.

1. ~/PromptGuard 에 clone해. 이미 있으면 git pull로 최신화해.
   비공개 저장소라 git clone이 인증 오류를 내면 `gh repo clone musangk/PromptGuard ~/PromptGuard`로 받아.
   다른 위치로 옮기거나 지우지 마. 설치된 hook이 이 경로를 가리키기 때문이야.
2. ~/PromptGuard/AGENTS.md를 끝까지 읽고, 0단계 절대 규칙부터 6단계 보고까지 그 순서 그대로 따라.
   진단으로 알 수 없는 것만 한 번에 묶어서 물어보고, 설정 파일은 dry-run diff를 보여준 뒤 내 승인을 받고 적용해.
3. 명령은 ~/PromptGuard/bin/promptguard로 실행해.
   project 범위로 설치한다면 대상 폴더는 지금 이 대화를 시작한 폴더야 (--project-dir).
4. 끝나면 docs/BLOCKING.md를 근거로 무엇이 막히고 무엇은 막히지 않는지 짧게 설명해 줘.
```

- 받는 위치를 `~/PromptGuard`로 고정한 이유: 설치된 hook이 이 저장소의 **절대경로**를 실행합니다. 저장소를 옮기거나 지우면 hook이 깨집니다 (§삭제 참고).
- AI는 clone할 때 git·네트워크 명령 실행 허락을 요청합니다.

### 이미 받아 둔 경우

저장소 폴더에서 CLI를 열고 다음과 같이 요청하세요.

| CLI | 시작 방법 |
|---|---|
| Claude Code | `/promptguard-setup` 또는 "PromptGuard 설치해줘" |
| Gemini CLI | `/promptguard-setup` 또는 "PromptGuard 설치해줘" |
| Codex | "AGENTS.md 보고 PromptGuard 설치해줘" |

## 설치 (직접)

```bash
git clone https://github.com/musangk/PromptGuard.git ~/PromptGuard   # 인증 오류 시: gh repo clone musangk/PromptGuard ~/PromptGuard
cd ~/PromptGuard
bin/promptguard doctor                                         # 환경 진단
bin/promptguard install --cli all --scope user                 # 변경 내용 미리보기 (dry-run)
bin/promptguard install --cli all --scope user --apply         # 적용 (기존 설정 자동 백업)
bin/promptguard secret add --label 개인PW                       # 개인 비밀값 등록 (해시로만 저장)
bin/promptguard uninstall --cli all --scope all --apply        # 제거 (전체 삭제는 아래 "삭제")
```

범위: `user`(~/.claude, ~/.gemini 등), `project`(현재 폴더), `managed`(조직 강제, 관리자 권한).

## 무엇을 탐지하나

> 차단 범위·실측 예시·검사하지 않는 경로·실패 시 동작은 [docs/BLOCKING.md](docs/BLOCKING.md)에 정리돼 있습니다.

| 유형 | 방식 | 기본 정책 (프롬프트) |
|---|---|---|
| EMAIL | 정규식 | 차단 |
| PHONE | 한국 휴대폰·유선, `+국가번호` | 차단 |
| RRN | 주민·외국인등록번호 (생년월일 검증) | 차단, 승인 불가 |
| CARD | 13~19자리 + Luhn 검증 | 차단, 승인 불가 |
| SECRET | `secret add`로 등록한 값 (HMAC-SHA256, 원문 미저장) | 차단, 승인 불가 |

응답은 검사하지 않는 것이 기본입니다(아래 "응답을 검사하지 않는 이유"). 정책은 `~/.promptguard/config.json`(개인)이나 managed 설정(조직)으로 바꿉니다.
저장소 안의 프로젝트 설정으로는 정책을 바꿀 수 없습니다. 열어 본 저장소가 보호를 끌 수 없게 하려는 의도입니다.

### 응답을 검사하지 않는 이유

이 프레임워크가 막는 것은 **외부로 나가는 유출**입니다. 응답은 들어오는 방향이라 그 자체로는 유출이 아닙니다.
- 모델이 예시로 지어낸 번호·메일에도 경고가 떠 오탐이 많고, 경고에 무뎌지게 만듭니다.
- 응답에 진짜 개인정보가 나왔다면 모델이 이미 그 값을 본 것이고, prehook이 보지 않는 경로(도구가 읽은 파일, MCP)로
  이미 전송된 뒤입니다. 응답 경고로는 막을 수 없으므로 그 경로 자체를 검사해야 합니다 ([TODO.md](TODO.md) 3번).

posthook은 v0.2의 가명 토큰 복원을 위해 설치만 해 둡니다. 조직에서 응답 감시가 필요하면 managed 설정에서
`"policy": {"response": {"on_detect": "warn"}}`으로 켤 수 있습니다.

## CLI별 동작

| CLI | prehook | posthook | 상태 |
|---|---|---|---|
| Claude Code | `UserPromptSubmit` → exit 2로 차단 | `Stop` (기본 비활성) | 실제 CLI로 검증 (2.1.x) |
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

# 4) 조직 정책 파일을 배포했다면 (purge가 경로를 알려줌)
sudo rm "/Library/Application Support/PromptGuard/config.json"

# 5) 마지막으로 저장소 폴더 삭제
```

- `purge`는 hook이 하나라도 남아 있으면 진행하지 않습니다. 이미 저장소를 지웠다면 각 CLI 설정 파일에서
  `promptguard ... hook` 명령이 들어간 항목을 직접 지우세요: `~/.claude/settings.json`, `~/.gemini/settings.json`,
  `~/.codex/hooks.json`, 프로젝트의 `.claude/`·`.gemini/`·`.codex/`, managed 설정.
- `--project-dir` 기본값은 현재 폴더입니다. 다른 프로젝트에 project 범위로 설치했다면 그 폴더를 지정해 1단계를 반복하세요.
- 설정이나 플러그인이 깨져 있어도 uninstall은 기본 어댑터로 동작합니다.

## 로컬에 저장되는 것 (`~/.promptguard`, 권한 0600)

| 파일 | 내용 |
|---|---|
| `config.json` | 개인 정책 (선택) |
| `secret.key`, `secrets.json` | HMAC 키, 비밀값의 라벨·길이·HMAC (원문 없음) |
| `audit.jsonl` | 탐지 기록: 유형, 마스킹된 값, 판정, 세션 ID (원문 없음) |

## 한계 (v0.1)

- 탐지는 정규식과 정확히 일치하는 비밀값 기반입니다. 이름·주소 같은 자유 형식 개인정보와 변형된 비밀값(대소문자 변경, 일부만 포함)은 탐지하지 않습니다.
- 검사 대상은 **사용자가 직접 입력한 프롬프트와 최종 응답 텍스트**뿐입니다. `@파일` 첨부, 도구가 읽은 파일 내용, MCP 결과는 검사하지 않습니다.
- Claude Code와 Gemini에는 응답을 고치는 hook이 없어, 응답 정책을 `warn`으로 켜도 경고만 할 수 있습니다.
- `[pii-ok]` 승인 시 접두어도 함께 전송됩니다 (hook이 프롬프트를 수정할 수 없음).
- 비밀값 키와 해시가 함께 유출되면 오프라인 사전 대입이 가능합니다.
