# AGENTS.md — PromptGuard 설치·설정 플레이북 (AI 에이전트용)

이 문서는 Claude Code / Gemini CLI / Codex 안의 AI 에이전트가 **이 저장소를 파악하고, 사용자를 인터뷰한 뒤,
PromptGuard를 설치·설정·검증**하기 위한 절차다. 사람용 개요는 `README.md`, 차단 수준(무엇을 막고 무엇을 못 막는지)은 `docs/BLOCKING.md`를 본다.

PromptGuard는 사용자가 LLM CLI에 입력한 프롬프트가 외부로 나가기 전에 **prehook**으로 개인정보·등록 비밀값을 검사해
차단하는 프레임워크다. **posthook**은 v0.1에서 기본 비활성(`response.on_detect: ignore`)이며 v0.2 복원 단계를 위해 설치만 해 둔다. 외부 의존성 없이 Python 3.9+ 표준 라이브러리만 쓴다.

## 0. 절대 규칙

1. **실제 개인정보·비밀값을 다루지 않는다.** 테스트는 합성 데이터만: `user@example.com`, `010-0000-1234`,
   `900101-1234567`, `4111 1111 1111 1111`. 비밀값 테스트는 임시 `--home`에 임의 문자열로.
2. **비밀값 원문을 사용자에게 묻거나 받지 않는다.** 등록은 사용자가 직접 터미널에서 `bin/promptguard secret add --label <이름>`
   을 실행하게 안내한다 (getpass 입력이라 화면·히스토리에 남지 않는다). Claude Code에서는 `! bin/promptguard secret add ...` 로 안내.
3. **설정 파일은 dry-run diff를 보여주고 승인받은 뒤에만 `--apply`** 한다. installer는 자동 백업
   (`*.bak-promptguard-<시각>`)을 만들고 우리 항목만 병합·제거한다. 다른 설정은 손대지 않는다.
4. `managed` 범위는 관리자 권한(sudo)이 필요하고 조직 전체에 강제된다. **별도로 명시적 승인**을 받는다.
5. `fail_mode`를 `open`으로 바꾸거나 탐지기를 끄는 변경은 보안 수준을 낮춘다. 사용자가 요청해도 영향(검사 실패 시
   프롬프트가 그대로 전송됨)을 설명하고 확인받는다.
6. hook 스키마가 **미검증(`verified=false`)인 어댑터(현재 codex)** 는 3단계 검증 없이 `--allow-unverified`로 적용하지 않는다.

## 1. 저장소·환경 파악 (질문 전에 먼저 할 것)

```bash
bin/promptguard doctor --json        # CLI 설치/버전/hook 지원 여부, 설치 상태(범위별), 정책, 등록 비밀값 수, 문제 목록
bin/promptguard selftest             # 실패하면 설치를 진행하지 말고 원인부터 보고
bin/promptguard config               # 현재 적용 중인 설정 (default < ~/.promptguard/config.json < managed)
```

구조는 `README.md`의 "구조"와 `docs/EXTENDING.md`를 본다. CLI별 지식은 `promptguard/adapters/*.py`에만 있다.

## 2. 인터뷰

doctor 결과로 알 수 있는 것은 묻지 않는다. 아래 중 **결정되지 않은 것만** 한 번에 묶어서 묻는다
(Claude Code는 AskUserQuestion, 그 외는 번호 목록으로).

| 항목 | 선택지 | 기본/권장 |
|---|---|---|
| 대상 CLI | claude / gemini / codex (doctor에서 installed=yes 인 것) | 설치된 것 전부 |
| 설치 범위 | `user`(본인 모든 프로젝트) / `project`(이 폴더만) / `managed`(조직 강제, sudo) | 개인 사용자는 `user`, 보안 담당자 배포는 `managed` |
| 프롬프트 탐지 시 정책 | `block`(취소·수정만) / `allow_with_ack`(`[pii-ok]` 접두어로 승인 전송 허용) / `warn` | `block` |
| 유형별 예외 | 예: EMAIL은 `allow_with_ack`, SECRET·RRN·CARD는 항상 `block` | 기본 설정 그대로 |
| 응답 검사 | `ignore` / `warn` (응답은 유출 경로가 아니고 오탐이 많음, README 참고) | `ignore` — 사용자가 묻지 않으면 질문하지 않는다 |
| 탐지기 | EMAIL / PHONE / RRN / CARD on·off, 허용 목록(회사 대표 메일 등) | 전부 on |
| 비밀값 등록 | 지금 등록할지 (사용자가 직접 실행) | 권장 |
| Codex | hook 미지원 버전이면 업그레이드할지 | 3단계 참고 |

사용자 정책 변경은 `~/.promptguard/config.json`에 **바뀐 키만** 쓴다 (기본값은 `config/default.json`, 깊은 병합).
조직 정책은 managed 설정 파일(`/Library/Application Support/PromptGuard/config.json`, Linux `/etc/promptguard/config.json`)에 쓴다.
예:

```json
{ "policy": { "prompt": { "on_detect": "allow_with_ack" } },
  "allowlist": { "values": ["help@company.example"], "email_domains": [] } }
```

## 3. CLI hook 지원 검증 (설치본 기준)

어댑터는 아래를 가정한다. **설치된 버전에서 사실인지 확인**하고, 다르면 해당 어댑터를 고친 뒤
`bin/promptguard selftest`를 다시 통과시킨다.

| CLI | prehook | posthook | 확인 방법 |
|---|---|---|---|
| Claude Code | `UserPromptSubmit` stdin `{"prompt"}` → exit 2 + stderr = 차단 | `Stop` stdin `{"last_assistant_message"\|"transcript_path"}` → stdout `{"systemMessage"}` | `claude --version`, 공식 hooks 문서 |
| Gemini CLI | `BeforeAgent` stdin `{"prompt"}` → stdout `{"decision":"deny","reason"}` + exit 2 | `AfterAgent` stdin `{"prompt_response"}` → `{"systemMessage"}` | doctor의 `hooks_supported` (번들에서 `fireAfterAgentEvent` 확인) |
| Codex | Claude 호환 가정 (`UserPromptSubmit`/`Stop`, `~/.codex/hooks.json`) | 동일 | **미검증.** doctor가 `hooks_supported=NO`면 업그레이드 필요 |

Codex 절차:
1. `hooks_supported=NO`이면 사용자에게 업그레이드 승인을 받고 `npm i -g @openai/codex@latest` 후 doctor 재실행.
2. 업그레이드 후 설치본의 hook 문서/`codex --help`/설정 스키마로 **파일 위치, 이벤트 이름, stdin 필드, 차단 방식,
   기능 플래그**를 확인한다.
3. 다르면 `promptguard/adapters/codex.py`의 `settings_path`/`install_spec`/`parse`/`render`를 고치고,
   맞는 것이 확인되면 `verified=False`를 제거한다. 확인 전에는 `--allow-unverified`로만 적용 가능하다.

## 4. 설치

```bash
bin/promptguard install --cli <claude|gemini|codex|all> --scope <user|project|managed> [--project-dir DIR]   # dry-run diff
bin/promptguard install ... --apply                                                                           # 승인 후
```

- hook 명령은 **현재 Python 인터프리터와 이 저장소의 절대경로**로 기록된다. 저장소를 옮기면 다시 설치해야 한다.
- Gemini는 hook 환경변수를 정리하므로 절대경로가 필수다 (이미 그렇게 생성됨).
- Gemini `project` 범위는 신뢰한 폴더에서만 hook이 실행된다.
- 설치 후 `bin/promptguard doctor`에서 해당 범위가 `on`인지 확인한다.

## 5. 검증 (합성 데이터만)

설치를 마치면 `docs/BLOCKING.md` §1·§4를 근거로 "무엇을 막고 무엇은 막지 못하는지"를 사용자에게 짧게 설명한다.


```bash
# 단위·계약·hook 서브프로세스 테스트
bin/promptguard selftest

# 실제 CLI (설치한 범위의 폴더에서)
claude -p "고객 user@example.com 에게 보낼 메일 초안 써줘"    # → "UserPromptSubmit operation blocked by hook" + PromptGuard 메시지
claude -p "파이썬 피보나치 함수 써줘"                         # → 정상 응답
gemini                                                       # 대화형에서 같은 프롬프트 입력 → deny 메시지
                                                             # (gemini -p 는 OAuth 로그인 상태가 아니면 인증 단계에서 멈춤)
bin/promptguard audit -n 5                                      # 차단/경고 기록 (마스킹된 값만)
```

- 차단 시 외부 요청은 없다: hook이 거부하면 CLI가 모델 호출 전에 턴을 끝낸다.
- 비밀값 검증: 사용자가 테스트용 값을 `secret add`로 등록한 뒤 그 값을 포함한 프롬프트 → `SECRET` 차단.
  끝나면 `bin/promptguard secret remove --label <이름>`.
- posthook은 기본 비활성이라 응답 관련 출력이나 감사 기록이 없는 것이 정상이다. 응답 정책을 `warn`으로 켠 경우에만
  경고(`systemMessage`)가 대화형 화면에 뜨며, `-p` 모드에서는 audit 로그로 확인한다.

## 6. 보고

사용자에게 다음을 짧게 보고한다: 설치한 CLI·범위·설정 파일 경로, 백업 파일 경로, 적용한 정책, 검증 결과
(통과/실패, 실패 시 출력 그대로), 남은 일(예: Codex 업그레이드, Gemini 대화형 확인), 롤백 방법:

```bash
bin/promptguard uninstall --cli <...> --scope <...> --apply     # 우리 hook만 제거 (백업도 남아 있음)
# 완전 삭제는 7단계
```

## 7. 삭제 요청을 받았을 때

순서를 지킨다. **hook 제거 → 확인 → 로컬 상태 삭제 → 저장소 삭제.** 저장소를 먼저 지우면 hook 명령이 실패한다.
Claude Code는 이를 차단으로 보지 않아 프롬프트가 검사 없이 전송되고, Gemini CLI는 반대로 모든 프롬프트를 거부한다.

1. `bin/promptguard doctor --json`으로 설치된 CLI·범위를 확인한다. 다른 폴더에 project 범위로 설치한 이력이 있는지
   사용자에게 묻고, 있으면 각 폴더에 `--project-dir`로 반복한다.
2. 무엇을 지울지 한 번에 묻는다: hook만 제거 / 로컬 상태까지(**등록 비밀값·감사 로그는 복구 불가**) /
   설정 백업(`*.bak-promptguard-*`)까지.
3. `bin/promptguard uninstall --cli all --scope all` dry-run diff를 보여주고, 승인 후 `--apply`.
   managed 범위는 `! sudo bin/promptguard uninstall --cli all --scope managed --apply`로 사용자가 직접 실행하게 안내한다.
4. `bin/promptguard doctor`로 모든 범위가 `-`인지 확인한다.
5. 로컬 상태를 지우기로 했다면 `bin/promptguard purge` 미리보기를 보여주고 승인 후 `--apply`
   (백업까지면 `--backups`). hook이 남아 있으면 purge는 거부한다. `--force`는 쓰지 않는다.
6. managed 정책 파일이 있으면 purge 출력의 `sudo rm` 명령을 사용자가 직접 실행하게 안내한다.
7. 저장소 폴더 삭제는 사용자가 직접 하게 안내하고, 지운 것과 남은 것(백업 경로 등)을 보고한다.

## 8. 개선 요청을 받았을 때

- 새 탐지 유형·사내 식별자 → `docs/EXTENDING.md`의 Detector 플러그인 (저장소 밖에 두고 config로 로딩).
- 새 CLI → CliAdapter 하나 추가. 계약 테스트(`tests/contract/`)를 통과해야 한다.
- 가명 처리·복원 등 로드맵 항목은 `TODO.md`. 착수 전에 해당 항목의 "결정 필요" 질문으로 사용자 인터뷰를 먼저 한다.
