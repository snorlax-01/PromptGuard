# AGENTS.md — PromptGuard 에이전트 안내

이 문서는 Claude Code / Gemini CLI / Codex 안의 AI 에이전트가 PromptGuard를 **설치·삭제·개선**할 때 따르는 규칙과 절차다.
사람용 개요는 `README.md`, 차단 수준(무엇을 막고 무엇을 못 막는지)은 `docs/BLOCKING.md`를 본다.

PromptGuard는 사용자가 LLM CLI에 입력한 프롬프트가 외부로 나가기 전에 **prehook**으로 개인정보·등록 비밀값을 검사해
차단하는 프레임워크다. **posthook**은 v0.1에서 기본 비활성(`response.on_detect: ignore`)이며 v0.2 복원 단계를 위해 설치만 해 둔다. 외부 의존성 없이 Python 3.9+ 표준 라이브러리만 쓴다.

## 0. 절대 규칙

모든 작업(설치·검증·삭제·개선)에 적용한다.

1. **실제 개인정보·비밀값을 다루지 않는다.** 테스트는 합성 데이터만: `user@example.com`, `010-0000-1234`,
   `900101-1234567`, `4111 1111 1111 1111`. 비밀값 테스트는 임시 `--home`에 임의 문자열로.
2. **비밀값 원문을 사용자에게 묻거나 받지 않는다.** 등록은 사용자가 직접 터미널에서 `bin/promptguard secret add --label <이름>`
   을 실행하게 안내한다 (getpass 입력이라 화면·히스토리에 남지 않는다). Claude Code에서는 `! bin/promptguard secret add ...` 로 안내.
3. **설정 파일은 dry-run diff를 보여주고 승인받은 뒤에만 `--apply`** 한다. installer는 자동 백업
   (`*.bak-promptguard-<시각>`)을 만들고 우리 항목만 병합·제거한다. 다른 설정은 손대지 않는다.
4. `managed` 범위는 관리자 권한(sudo)이 필요하고 조직 전체에 강제된다. **별도로 명시적 승인**을 받는다.
5. `fail_mode`를 `open`으로 바꾸거나 탐지기를 끄는 변경은 보안 수준을 낮춘다. 사용자가 요청해도 영향(검사 실패 시
   프롬프트가 그대로 전송됨)을 설명하고 확인받는다.
6. hook 스키마가 **미검증(`verified=false`)인 어댑터(현재 codex)** 는 `docs/guide/installation.md` Step 3 검증 없이
   `--allow-unverified`로 적용하지 않는다.

7. **Windows**에서 Python·git이 없으면 `docs/guide/installation.md` Step 0-W대로 **승인을 받아** winget으로 설치한다.
   승인 없이 설치하지 않고, winget이 안 되면 다른 설치 경로를 임의로 쓰지 말고 직접 설치 링크를 안내한 뒤 멈춘다.
   Windows는 user/project 범위만 지원하고 실기 검증 전이다. 설치 후 `scripts/verify-windows.ps1`를 실행하고,
   FAIL이 있으면 설치 완료로 보고하지 않는다. 명령은 `bin\promptguard.cmd`로 실행한다.

## 1. 설치 요청을 받았을 때

**`docs/guide/installation.md`의 "For LLM Agents"를 원문 그대로 읽고 Step 1부터 Step 6까지 순서대로 따른다.**
이미 저장소 안이므로 Step 0(clone)은 건너뛰고, 대화를 시작한 폴더(현재 폴더)를 `START_DIR`로 쓴다.

구조는 `README.md`의 "구조"와 `docs/EXTENDING.md`를 본다. CLI별 지식은 `promptguard/adapters/*.py`에만 있다.

## 2. 삭제 요청을 받았을 때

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

## 3. 개선 요청을 받았을 때

- 새 탐지 유형·사내 식별자 → `docs/EXTENDING.md`의 Detector 플러그인 (저장소 밖에 두고 config로 로딩).
- 새 CLI → CliAdapter 하나 추가. 계약 테스트(`tests/contract/`)를 통과해야 한다.
- 가명 처리·복원 등 로드맵 항목은 `TODO.md`. 착수 전에 해당 항목의 "결정 필요" 질문으로 사용자 인터뷰를 먼저 한다.
