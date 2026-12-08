from collections import Counter

from promptguard.actions.report import findings_table
from promptguard.core.interfaces import BLOCK, FILE, Action


def _type_summary(findings):
    return ", ".join("%s %d건" % (t, n) for t, n in sorted(Counter(f.type for f in findings).items()))


class BlockAction(Action):
    name = "block"
    verdicts = (BLOCK,)

    def apply(self, event, decision, outcome):
        if event.direction == FILE:
            return self._file(event, decision, outcome)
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

    def _file(self, event, decision, outcome):
        path = event.payload.get("path", "?")
        source = event.payload.get("source")
        partial = "  (앞부분 %d바이트만 검사함)" % self.ctx.config.get("file_scan", {}).get("max_bytes", 0) \
            if event.payload.get("truncated") is True else ""
        if source == "read_tool":
            head = "[PromptGuard] AI가 읽으려던 파일에서 개인정보/비밀값 %d건이 감지되어 읽기를 차단했습니다."
            tail = "  파일에서 해당 값을 지우거나 가린 뒤 다시 요청하세요."
            outcome.model_context = (
                "[PromptGuard] %s 파일에 개인정보/비밀값(%s)이 있어 읽기를 차단했습니다. "
                "Bash(cat, head 등)·Grep 등 다른 방법으로 이 파일 내용을 읽으려 하지 마세요. "
                "사용자에게 파일에서 해당 값을 지우거나 가린 뒤 다시 요청하라고 안내하세요."
                % (path, _type_summary(decision.findings)))
        else:
            head = "[PromptGuard] 첨부한 파일에서 개인정보/비밀값 %d건이 감지되어 전송을 차단했습니다. 외부로 전송된 내용은 없습니다."
            tail = "  첨부(@)를 빼거나 파일에서 해당 값을 지운 뒤 다시 입력하세요."
        lines = [head % len(decision.findings), "  파일: %s%s" % (path, partial),
                 findings_table(event, decision.findings), "", tail]
        outcome.block = True
        outcome.user_message = "\n".join(lines)
        return outcome
