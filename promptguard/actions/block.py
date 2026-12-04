from promptguard.actions.report import findings_table
from promptguard.core.interfaces import BLOCK, Action


class BlockAction(Action):
    name = "block"
    verdicts = (BLOCK,)

    def apply(self, event, decision, outcome):
        marker = self.ctx.config.get("ack_marker", "")
        lines = [
            "[PromptGuard] 프롬프트에서 개인정보/비밀값 %d건이 감지되어 전송을 차단했습니다. 외부로 전송된 내용은 없습니다."
            % len(decision.findings),
            findings_table(event, decision.findings),
            "",
            "다음 중 하나를 선택하세요:",
            "  1) 취소: 아무것도 하지 않으면 됩니다.",
            "  2) 수정: 위 값을 지우거나 바꾼 뒤 다시 입력하세요.",
        ]
        if decision.ack_allowed and marker:
            lines.append("  3) 그래도 전송: 맨 앞에 %s 를 붙여 다시 입력하세요. (감사 로그에 기록됩니다)" % marker)
        outcome.block = True
        outcome.user_message = "\n".join(lines)
        return outcome
