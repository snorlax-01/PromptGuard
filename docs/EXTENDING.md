# 확장 가이드

PromptGuard의 코어(`promptguard/core/`)는 파이프라인만 소유합니다. 기능을 추가할 때 코어는 고치지 않습니다.

```
CliAdapter.parse → Detector* → Policy → Action* → AuditSink* → CliAdapter.render
```

인터페이스: `promptguard/core/interfaces.py`

## 플러그인 로딩

저장소 밖에 모듈을 두고 `~/.promptguard/config.json`(또는 managed config)에 등록합니다.

```json
{
  "plugin_paths": ["/opt/company/promptguard-plugins"],
  "plugins": ["corp_employee_id"],
  "detectors": { "employee_id": { "type": "employee_id", "enabled": true, "prefix": "EMP" } },
  "policy": { "prompt": { "by_type": { "EMPLOYEE_ID": "allow_with_ack" } } }
}
```

모듈은 `register(registry)`를 제공합니다. `registry.add(kind, name, cls)`에서 kind는
`detector | policy | action | sink | adapter` 중 하나입니다.
플러그인 로딩에 실패하면 프롬프트는 차단됩니다 (`fail_mode: closed`).

## 1. Detector — 새 탐지 유형

전체 예시: `examples/plugins/corp_employee_id.py`

```python
from promptguard.core.interfaces import Detector, Finding

class MyDetector(Detector):
    name = "my_detector"
    def detect(self, text):
        # self.config: config.detectors.<key>, self.ctx.home: 상태 디렉터리
        return [Finding(type="MY_TYPE", start=s, end=e, detector=self.name, masked="MY-****")]
```

규칙:
- `masked`에 원문을 넣지 않는다. 사용자 화면과 감사 로그에는 `masked`만 기록된다.
- 범위가 겹치면 더 긴 것, 그다음 `priority`가 낮은 것이 남는다.
- 정책은 `type` 단위로 정한다 (`policy.prompt.by_type`).

## 2. Policy

`decide(event, findings) -> Decision(verdict, findings, ack_allowed, reason)`.
판정 값은 `allow`, `warn`, `block`입니다. 기본 `rules` 정책으로 부족할 때만 교체합니다 (`policy.type`).

## 3. Action

`verdicts`에 반응할 판정을 적고, `apply(event, decision, outcome) -> outcome`으로 `Outcome`
(`block`, `user_message`, `model_context`)을 채웁니다. 실행 순서는 config의 `actions` 목록 순서입니다.
v0.2의 가명 처리도 이 확장점으로 추가할 예정입니다 (TODO.md).

## 4. CliAdapter — 새 LLM CLI 지원

CLI별 지식은 어댑터 하나에 모입니다. installer와 doctor는 어댑터를 호출하기만 합니다.

| 메서드 | 역할 |
|---|---|
| `hook_events` | `{네이티브 이벤트 이름: "prompt" \| "response" \| "file"}` (prompt 이벤트 최소 1개). `file`은 파일 읽기 도구 실행 전 hook |
| `parse(hook, payload, ctx)` | hook stdin JSON → `Event` (해당 없으면 `None`) |
| `render(event, outcome)` | `Outcome` → `HookReply(exit_code, stdout, stderr)`. 차단은 exit ≠ 0 또는 CLI의 명시적 deny 응답 |
| `attachments(event, ctx)` | (선택) 프롬프트에 첨부된 파일 경로 목록. 기본은 `[]`. 파일 검사(`file_scan`)가 켜져 있으면 코어가 읽어 검사 |
| `settings_path(scope, home, project_dir)` | user/project/managed 설정 파일 위치 (미지원 범위는 `ValueError`) |
| `install_spec(scope, command_for, home, project_dir)` | 병합할 hook 항목. 스키마를 확인하지 않았으면 `verified=False` |
| `verify()` | 설치 여부, 버전, hook 지원 여부 |

등록: `registry.add("adapter", "mycli", MyCliAdapter)`. 등록만 하면 `bin/promptguard install --cli mycli ...`,
`--cli all`, `doctor`, `hook mycli <event>`에 자동으로 포함됩니다.

## 5. AuditSink

`record(event, decision)`. 원문(`event.text`)을 외부로 보내지 마세요. `decision.findings`의 `type`과 `masked`만 사용합니다.

## 검증

```bash
bin/promptguard selftest     # 계약 테스트가 config에 등록된 플러그인까지 검사
bin/promptguard detect "사번 EMP-123456"
```
