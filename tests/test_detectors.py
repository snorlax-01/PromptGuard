import unittest

from tests.detectors_util import pipeline_for as make_pipeline
from tests.helpers import TempHome


class RegexPIITest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome()
        self.pipeline = make_pipeline(self.home.path)

    def tearDown(self):
        self.home.cleanup()

    def types(self, text):
        return [f.type for f in self.pipeline.inspect(text)]

    def test_positive(self):
        cases = {
            "메일은user@example.com입니다": ["EMAIL"],
            "010-1234-5678": ["PHONE"],
            "01012345678": ["PHONE"],
            "+82 10-1234-5678": ["PHONE"],
            "02-123-4567": ["PHONE"],
            "+1 415 555 0132": ["PHONE"],
            "900101-1234567": ["RRN"],
            "4111 1111 1111 1111": ["CARD"],
            "5555-5555-5555-4444": ["CARD"],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.types(text), expected)

    def test_negative(self):
        for text in ["버전 1.2.3", "2024-12-05 회의", "주문번호 1234567890123", "a@b", "ID 991399-1234567",
                     "4111 1111 1111 1112", "user at example dot com", "포트 8080, PID 12345"]:
            with self.subTest(text=text):
                self.assertEqual(self.types(text), [])

    def test_masked_never_contains_raw(self):
        text = "user@example.com 010-1234-5678 900101-1234567 4111111111111111"
        for f in self.pipeline.inspect(text):
            raw = text[f.start:f.end]
            self.assertNotEqual(f.masked, raw)
            self.assertNotIn(raw, f.masked)

    def test_overlap_keeps_single_finding(self):
        # 13 digits that look like both an RRN and a card candidate: one finding only.
        found = self.pipeline.inspect("9001011234567")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].type, "RRN")

    def test_allowlist(self):
        home = TempHome(config={"allowlist": {"values": ["help@corp.example"], "email_domains": ["noreply.example"]}})
        try:
            p = make_pipeline(home.path)
            self.assertEqual([f.type for f in p.inspect("help@corp.example, bot@noreply.example, me@corp.example")],
                             ["EMAIL"])
        finally:
            home.cleanup()

    def test_type_toggle(self):
        home = TempHome(config={"detectors": {"regex_pii": {"types": {"PHONE": False}}}})
        try:
            self.assertEqual(make_pipeline(home.path).inspect("010-1234-5678"), [])
        finally:
            home.cleanup()


if __name__ == "__main__":
    unittest.main()
