"""The pipeline the framework owns: inspect -> decide -> act -> audit."""
from typing import List

from promptguard.core.interfaces import ALLOW, PROMPT, Context, Decision, Event, Finding, Outcome


class Pipeline:
    def __init__(self, ctx: Context, detectors, policy, actions, sinks):
        self.ctx = ctx
        self.detectors = detectors
        self.policy = policy
        self.actions = actions
        self.sinks = sinks
        allow = ctx.config.get("allowlist", {})
        self._allow_values = {v.lower() for v in allow.get("values", [])}
        self._allow_domains = {d.lower().lstrip("@") for d in allow.get("email_domains", [])}

    @classmethod
    def from_config(cls, ctx: Context, registry):
        cfg = ctx.config
        detectors = []
        for name, dcfg in cfg.get("detectors", {}).items():
            if dcfg.get("enabled", True):
                detectors.append(registry.get("detector", dcfg.get("type", name))(dcfg, ctx))
        pcfg = cfg.get("policy", {})
        policy = registry.get("policy", pcfg.get("type", "rules"))(pcfg, ctx)
        actions = [registry.get("action", name)(cfg.get("action_options", {}).get(name, {}), ctx)
                   for name in cfg.get("actions", [])]
        sinks = [registry.get("sink", s["type"])(s, ctx)
                 for s in cfg.get("audit", {}).get("sinks", []) if s.get("enabled", True)]
        return cls(ctx, detectors, policy, actions, sinks)

    def _allowed(self, text: str, f: Finding) -> bool:
        value = text[f.start:f.end].lower()
        if value in self._allow_values:
            return True
        return f.type == "EMAIL" and value.rsplit("@", 1)[-1] in self._allow_domains

    def inspect(self, text: str) -> List[Finding]:
        found = []
        for det in self.detectors:
            found.extend(det.detect(text))
        found = [f for f in found if not self._allowed(text, f)]
        # Keep the longest / highest-priority finding where spans overlap.
        found.sort(key=lambda f: (f.start, -(f.end - f.start), f.priority))
        result, last_end = [], -1
        for f in found:
            if f.start >= last_end:
                result.append(f)
                last_end = f.end
        return result

    def run(self, event: Event) -> Outcome:
        marker = self.ctx.config.get("ack_marker", "")
        if event.direction == PROMPT and marker and event.text.lstrip().startswith(marker):
            event.acknowledged = True
        findings = self.inspect(event.text)
        decision: Decision = self.policy.decide(event, findings)
        outcome = Outcome()
        for action in self.actions:
            if decision.verdict in action.verdicts:
                outcome = action.apply(event, decision, outcome)
        # Only decisions that did something are audited; an ignored finding is not a record.
        for sink in self.sinks:
            if decision.verdict != ALLOW or sink.config.get("record_clean", False):
                sink.record(event, decision)
        return outcome
