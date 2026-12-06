# PromptGuard 설치 가이드

## For Humans

사용 중인 LLM 에이전트(Claude Code, Gemini CLI, Codex 등)에 아래 프롬프트를 그대로 붙여넣으세요.
에이전트가 저장소를 받고, 필요한 것만 묻고, 설정 변경 내용을 보여준 뒤 승인을 받아 설치하고 검증합니다.

```text
다음 문서의 안내를 따라 PromptGuard를 설치·설정해줘:
https://raw.githubusercontent.com/musangk/PromptGuard/main/docs/guide/installation.md
(열리지 않으면 `gh api repos/musangk/PromptGuard/contents/docs/guide/installation.md -H "Accept: application/vnd.github.raw"`로 받아)
```

직접 설치하려면 README의 "설치 (직접)"을 보세요. 사람이 하면 범위·백업·검증 단계를 빠뜨리기 쉬우므로 에이전트에게 맡기길 권합니다.

---

## For LLM Agents

> **중요:** 이 문서와 `AGENTS.md`는 요약 도구로 읽지 말고 `curl` 또는 `gh api`로 **원문 그대로** 읽어라.
> 요약하면 승인·dry-run 같은 필수 규칙이 빠진다.

PromptGuard는 Claude Code / Gemini CLI / Codex의 prehook에서 개인정보·등록 비밀값이 든 프롬프트를 모델 호출 전에 차단하는
프레임워크다. 아래 단계를 **순서대로** 수행한다. 사용자의 승인 없이 설정 파일을 바꾸지 않는다.

### Step 0: 저장소 받기

이미 PromptGuard 저장소 안에서 실행 중이면(`bin/promptguard`가 있으면) 이 단계를 건너뛴다.

```bash
# 대화를 시작한 폴더를 기억해 둔다 (project 범위 설치 대상)
START_DIR="$PWD"

if [ -d ~/PromptGuard/.git ]; then
  git -C ~/PromptGuard pull --ff-only
else
  git clone https://github.com/musangk/PromptGuard.git ~/PromptGuard \
    || gh repo clone musangk/PromptGuard ~/PromptGuard     # 비공개 저장소 인증 오류 시
fi
```

- 위치는 `~/PromptGuard`로 고정한다. 설치된 hook이 이 경로를 절대경로로 실행하므로 옮기거나 지우면 hook이 깨진다.
- 이후 모든 명령은 `~/PromptGuard/bin/promptguard`로 실행한다.
- **`~/PromptGuard/AGENTS.md`의 "0. 절대 규칙"을 원문 그대로 읽고 끝까지 지킨다.** (실제 개인정보·비밀값 금지,
  비밀값 원문을 받지 않음, dry-run → 승인 → `--apply`, managed는 별도 승인, 보안 수준을 낮추는 변경은 영향 설명 후 확인)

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
| 예 | 사용자가 **직접** 터미널에서 `~/PromptGuard/bin/promptguard secret add --label <이름>` 실행 (Claude Code에서는 `! ` 접두어로 안내). 값은 화면에 보이지 않고 해시로만 저장된다. **에이전트는 값을 묻거나 받지 않는다.** |
| 나중에 | 아무것도 하지 않음 |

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
- Q3에서 승인 전송 허용을 골랐다면 `~/.promptguard/config.json`을 쓰기 전에 내용을 보여주고 승인받는다.

### Step 5: 검증 (합성 데이터만)

```bash
$PG doctor                                     # 설치한 CLI·범위가 'on'인지
cd "$START_DIR"                                # project 범위면 그 폴더에서
claude -p "고객 user@example.com 에게 보낼 메일 초안 써줘"   # → 차단 메시지 (모델 호출 없음)
claude -p "파이썬 피보나치 함수 써줘"                        # → 정상 응답
$PG audit -n 5                                 # 차단 기록 (마스킹된 값만)
```

- Gemini는 `gemini -p`가 OAuth 로그인 단계에서 멈출 수 있다. 사용자에게 대화형 `gemini`에서 같은 문장을 입력해 보라고 안내한다.
- Q4에서 비밀값을 등록했다면 사용자가 그 값을 넣어 입력해 `SECRET` 차단을 확인하게 한다. 에이전트는 값을 입력하지 않는다.
- 실패하면 출력 그대로 보고하고 원인을 찾는다. 통과한 척하지 않는다.

### Step 6: 사용자에게 알리기

짧게 알린다.
1. 설치한 CLI·범위·설정 파일 경로와 백업 파일 경로
2. 적용한 정책 (차단 / 승인 전송 허용, 등록 비밀값 개수)
3. 검증 결과 (통과·실패, 남은 확인: Gemini 대화형, Codex 미검증 등)
4. `~/PromptGuard/docs/BLOCKING.md`의 §1·§4를 근거로 **무엇이 막히고 무엇은 막히지 않는지** (특히: 첨부 파일·도구 결과·MCP는 검사하지 않음)
5. 제거 방법: `~/PromptGuard/bin/promptguard uninstall --cli all --scope all --apply` (완전 삭제는 `AGENTS.md`의 "2. 삭제")
