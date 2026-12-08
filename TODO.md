# TODO — v0.2 이후

각 항목의 **결정 필요** 질문은 착수 전에 사용자 인터뷰로 확정합니다 (AGENTS.md "3. 개선").

## 1. 가명 처리 후 전송 + 로컬 복원 (v0.2 핵심)

목표: 개인정보를 `<EMAIL_1>` 같은 토큰으로 바꿔 전송하고, 토큰↔원본 매핑은 로컬에만 둔 채 응답의 토큰을 원래 값으로 복원한다.
모델이 토큰을 바꾸거나 빠뜨린 경우에는 값을 추정하지 않는다.

조사된 제약 (2026-12 기준 설치본):
- **Claude Code**: `UserPromptSubmit`은 프롬프트를 바꿀 수 없고, 응답을 고치는 hook도 없다.
  → `ANTHROPIC_BASE_URL`로 로컬 리버스 프록시를 두고 요청 본문을 치환, SSE 응답을 복원해야 한다.
- **Gemini CLI 0.58**: `BeforeModel`(llm_request 수정)과 `AfterModel`(llm_response 수정)이 있다.
  다만 AfterModel은 **스트리밍 chunk마다** 호출되고, 수정된 응답은 text part만으로 다시 만들어지므로 같은 chunk의
  functionCall part가 사라질 수 있다. API 키 모드에서는 `GOOGLE_GEMINI_BASE_URL`로 프록시 방식도 가능하다.
- **Codex**: `OPENAI_BASE_URL`로 프록시 가능 (ChatGPT 로그인 시 upstream은 `chatgpt.com/backend-api/codex`).
  요청 본문이 zstd 압축일 수 있다.

구현 방향 (이미 정해진 것): 코어 수정 없이 `Action`(pseudonymize, restore)과 프록시 모듈을 추가한다. 이것으로 프레임워크 설계를 검증한다.

**결정 필요:**
- 프록시가 꺼져 있을 때 fail-closed(전송 차단) vs fail-open(경고)
- 프록시가 해석할 수 없는 본문(압축·바이너리)의 처리
- 매핑 vault의 범위(세션별 / 전역)와 보관 기간, 암호화 여부
- 치환 범위: 사용자 입력만 vs 시스템 프롬프트·도구 결과·히스토리 전체
- 스트리밍에서 토큰이 chunk 경계에서 잘릴 때 보류(hold-back) 방식
- thinking/서명 블록, encrypted reasoning은 건드리지 않는 규칙
- 프록시 상시 실행 방식 (launchd/systemd vs 런처 명령)

## 2. 비밀값 탐지 고도화
- 변형 탐지: 대소문자, 앞뒤 공백, 일부 포함, leet 치환 (해시 방식과의 트레이드오프)
- 키 보호: OS 키체인(macOS Keychain) 연동
- 조직 공용 비밀 목록(managed) 배포

## 3. 탐지 범위 확대
- ~~Claude Code `@파일` 첨부, Read 도구~~ → v0.1 `file_scan`(선택)으로 구현
- Gemini CLI `@파일`·`read_file`(`BeforeTool`), Codex 파일 읽기
- Bash·Grep 출력, MCP 결과: 실행 후 hook(`PostToolUse`)으로 결과가 모델에 전달되는 것을 막을 수 있는지 확인 필요
- 이름·주소 탐지 (NER 플러그인, 로컬 모델)
- 사업자등록번호, 여권번호, 계좌번호, API 키 패턴(AWS/GCP/GitHub 토큰)

## 4. 운영
- 중앙 정책 배포와 버전 관리 (managed config 서명)
- AuditSink: SIEM/Syslog 전송
- Codex 어댑터 검증 (hook 지원 버전 확인 후 `verified=True`)
- Windows 경로/쉘 지원 — **부분 완료**: hook 명령 인용(cmd·Git Bash), UTF-8 입출력(cp949), managed 미지원 처리,
  ACL, `bin/promptguard.cmd`, `scripts/verify-windows.ps1`. **남은 것:** 실제 Windows에서 Claude/Gemini/Codex hook 실행 셸 확인
  (PowerShell로 실행한다면 `& ` 접두어 필요), Codex Windows 패키지의 플랫폼 디렉터리명 확인, Windows managed 경로 지원 여부 결정
- 대화형 검토 UI (현재는 차단 메시지 후 재입력)
