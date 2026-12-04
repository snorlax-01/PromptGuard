"""Contract tests every registered plugin must pass — built-in or external.

External plugins are picked up through the user's config (`plugins`), so running
`promptguard selftest` after adding a plugin checks it against the same contract.
"""
import unittest

from promptguard.core.config import load_config
from promptguard.core.interfaces import (ALLOW, BLOCK, PROMPT, RESPONSE, WARN, Action, CliAdapter, Context, Decision,
                                      Detector, Event, Finding, HookReply, InstallSpec, Outcome, Policy)
from promptguard.core.registry import build_registry
from tests.helpers import TempHome

SAMPLE = "메일 user@example.com, 전화 010-1234-5678, 그리고 평범한 문장."


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome()
        self.config = load_config(self.home.path)
        self.ctx = Context(config=self.config, home=self.home.path)
        self.registry = build_registry(self.config)

    def tearDown(self):
        self.home.cleanup()

    def test_detectors(self):
        for name in self.registry.names("detector"):
            with self.subTest(detector=name):
                det = self.registry.get("detector", name)({}, self.ctx)
                self.assertIsInstance(det, Detector)
                self.assertEqual(det.detect(""), [])
                for f in det.detect(SAMPLE):
                    self.assertIsInstance(f, Finding)
                    self.assertTrue(0 <= f.start < f.end <= len(SAMPLE))
                    self.assertNotIn(SAMPLE[f.start:f.end], f.masked)

    def test_policies(self):
        finding = Finding(type="EMAIL", start=0, end=1, detector="t", masked="*")
        for name in self.registry.names("policy"):
            with self.subTest(policy=name):
                pol = self.registry.get("policy", name)(self.config.get("policy", {}), self.ctx)
                self.assertIsInstance(pol, Policy)
                for direction in (PROMPT, RESPONSE):
                    event = Event(cli="t", hook="t", direction=direction, text="x")
                    self.assertEqual(pol.decide(event, []).verdict, ALLOW)
                    self.assertIn(pol.decide(event, [finding]).verdict, (ALLOW, WARN, BLOCK))

    def test_actions(self):
        finding = Finding(type="EMAIL", start=0, end=1, detector="t", masked="*")
        for name in self.registry.names("action"):
            with self.subTest(action=name):
                act = self.registry.get("action", name)({}, self.ctx)
                self.assertIsInstance(act, Action)
                self.assertTrue(act.verdicts)
                for verdict in act.verdicts:
                    out = act.apply(Event(cli="t", hook="t", direction=PROMPT, text="x"),
                                    Decision(verdict, [finding]), Outcome())
                    self.assertIsInstance(out, Outcome)

    def test_adapters(self):
        for name in self.registry.names("adapter"):
            with self.subTest(adapter=name):
                ad = self.registry.get("adapter", name)()
                self.assertIsInstance(ad, CliAdapter)
                self.assertIn(PROMPT, ad.hook_events.values(), "adapter needs a prehook")
                for hook, direction in ad.hook_events.items():
                    event = ad.parse(hook, {"prompt": "hi", "prompt_response": "hi",
                                            "last_assistant_message": "hi"}, self.ctx)
                    self.assertEqual((event.direction, event.text), (direction, "hi"))
                    blocked = ad.render(event, Outcome(block=True, user_message="m"))
                    self.assertIsInstance(blocked, HookReply)
                    self.assertNotEqual(blocked.exit_code, 0, "block must not exit 0")
                    self.assertEqual(ad.render(event, Outcome()).exit_code, 0)
                self.assertIsNone(ad.parse("NoSuchEvent", {}, self.ctx))
                spec = ad.install_spec("user", lambda e: "cmd " + e, "/h", "/p")
                self.assertIsInstance(spec, InstallSpec)
                self.assertEqual(set(spec.hooks), set(ad.hook_events))


if __name__ == "__main__":
    unittest.main()
