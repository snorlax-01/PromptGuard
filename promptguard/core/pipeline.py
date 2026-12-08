"""The pipeline the framework owns: inspect -> decide -> act -> audit."""
from typing import List

import dataclasses

from promptguard.core.interfaces import ALLOW, BLOCK, PROMPT, WARN, Context, Decision, Event, Finding, Outcome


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

    def _strictness(self, direction: str, f: Finding) -> int:
        """How strictly the policy treats this finding on its own (higher = stricter)."""
        d = self.policy.decide(Event(cli="", hook="", direction=direction, text=""), [f])
        if d.verdict == BLOCK:
            return 2 if d.ack_allowed else 3
        return 1 if d.verdict == WARN else 0

    def inspect(self, text: str, direction: str = PROMPT) -> List[Finding]:
        found = []
        for det in self.detectors:
            found.extend(det.detect(text))
        found = [f for f in found if not self._allowed(text, f)]
        # Where spans overlap, keep the finding the policy treats most strictly (then the
        # lowest priority number, then the longest), so an enclosing value of a laxer type
        # (e.g. an e-mail) cannot hide a stricter one (a secret, RRN or card) inside it.
        ranked = sorted(found, key=lambda f: (-self._strictness(direction, f), f.priority,
                                              -(f.end - f.start), f.start))
        kept, hides = [], {}
        for f in ranked:
            hit = next((i for i, k in enumerate(kept) if f.start < k.end and k.start < f.end), None)
            if hit is None:
                kept.append(f)
            else:
                hides[hit] = True
        # A kept finding's masked text may reveal part of a dropped value that overlaps it.
        for i in hides:
            k = kept[i]
            kept[i] = dataclasses.replace(k, masked="[%s%s: 다른 탐지값과 겹쳐 전체 가림]"
                                          % (k.type, " " + k.label if k.label else ""))
        return sorted(kept, key=lambda f: f.start)

    def run(self, event: Event) -> Outcome:
        marker = self.ctx.config.get("ack_marker", "")
        if event.direction == PROMPT and marker and event.text.lstrip().startswith(marker):
            event.acknowledged = True
        findings = self.inspect(event.text, event.direction)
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
