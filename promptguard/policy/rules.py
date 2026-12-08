"""Rule policy: a mode per direction, optionally overridden per finding type.

Modes, strictest first: block > allow_with_ack > warn > ignore.
When several finding types are present, the strictest mode wins.
"""
from promptguard.core.interfaces import ALLOW, BLOCK, OUTBOUND, WARN, Decision, Policy

STRICTNESS = ["ignore", "warn", "allow_with_ack", "block"]


class RulesPolicy(Policy):
    name = "rules"

    def _mode(self, direction, findings):
        rules = self.config.get(direction, {})
        default = rules.get("on_detect", "block" if direction in OUTBOUND else "ignore")
        by_type = rules.get("by_type", {})
        modes = [by_type.get(f.type, default) for f in findings]
        return max(modes, key=STRICTNESS.index)

    def decide(self, event, findings):
        if not findings:
            return Decision(ALLOW)
        mode = self._mode(event.direction, findings)
        if mode == "ignore":
            return Decision(ALLOW, findings)
        if mode == "warn":
            return Decision(WARN, findings)
        if mode == "allow_with_ack":
            if event.acknowledged:
                return Decision(WARN, findings, reason="acknowledged")
            return Decision(BLOCK, findings, ack_allowed=True)
        return Decision(BLOCK, findings)
