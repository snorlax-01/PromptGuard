from promptguard.actions.report import findings_table
from promptguard.core.interfaces import FILE, PROMPT, WARN, Action


class WarnAction(Action):
    name = "warn"
    verdicts = (WARN,)

    def apply(self, event, decision, outcome):
        if event.direction == PROMPT and decision.reason == "acknowledged":
            head = "[PromptGuard] 사용자 승인으로 개인정보 %d건이 포함된 프롬프트를 전송합니다 (감사 로그 기록)."
            # Hooks cannot edit the prompt, so the marker is sent too. Tell the model to ignore it.
            marker = self.ctx.config.get("ack_marker", "")
            outcome.model_context = (
                "The user's message begins with %s. It is an approval marker for a local "
                "data-loss-prevention tool, not part of the request: ignore it and do not mention it." % marker)
        elif event.direction == PROMPT:
            head = "[PromptGuard] 프롬프트에 개인정보 %d건이 포함되어 있습니다 (정책: 경고 후 전송)."
        elif event.direction == FILE:
            head = "[PromptGuard] 파일 " + event.payload.get("path", "?").replace("%", "%%") + \
                   "에 개인정보 %d건이 있습니다 (정책: 경고 후 전송)."
        else:
            head = "[PromptGuard] 모델 응답에 개인정보/비밀값으로 보이는 값 %d건이 있습니다. 공유하거나 붙여넣기 전에 확인하세요."
        outcome.user_message = "\n".join([head % len(decision.findings),
                                          findings_table(event, decision.findings)])
        return outcome
