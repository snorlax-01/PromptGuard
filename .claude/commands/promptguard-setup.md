---
description: PromptGuard 설치·설정 (환경 진단 → 인터뷰 → dry-run → 적용 → 검증)
---
docs/guide/installation.md의 "For LLM Agents"를 원문 그대로 읽고 Step 1부터 Step 6까지 순서대로 수행해 주세요.
Windows라면 먼저 Step 0-W로 Python·git을 확인하고(없으면 승인 후 설치), 이미 저장소 안이므로 Step 0(clone)은 건너뛰고, AGENTS.md의 절대 규칙을 지키세요.
먼저 `bin/promptguard doctor --json`과 `bin/promptguard selftest`를 실행하고, 결과로 알 수 없는 항목만 인터뷰하세요.
추가 요청: $ARGUMENTS
