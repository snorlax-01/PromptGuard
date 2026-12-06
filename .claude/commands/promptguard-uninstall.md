---
description: PromptGuard 삭제 (hook 제거 → 확인 → 로컬 상태 삭제 → 저장소 삭제 안내)
---
AGENTS.md의 "2. 삭제 요청을 받았을 때" 절차를 순서대로 수행해 주세요.
먼저 `bin/promptguard doctor --json`으로 설치 상태를 확인하고, 무엇을 지울지(hook만 / 로컬 상태까지 / 설정 백업까지) 한 번에 물어보세요.
모든 단계는 dry-run을 먼저 보여주고 승인받은 뒤 `--apply` 하세요.
추가 요청: $ARGUMENTS
