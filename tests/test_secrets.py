import os
import stat
import unittest

from promptguard import osenv
from promptguard.secrets_store import SecretStore
from tests.detectors_util import pipeline_for
import json

from tests.helpers import TempHome, run_hook

SECRET = "Test-Secr3t!value"   # synthetic, never a real secret


class SecretStoreTest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome()
        self.store = SecretStore(self.home.path)
        self.store.add("테스트PW", SECRET)

    def tearDown(self):
        self.home.cleanup()

    def test_plaintext_never_on_disk(self):
        for name in os.listdir(self.home.path):
            with open(os.path.join(self.home.path, name), "rb") as f:
                self.assertNotIn(SECRET.encode(), f.read(), name)

    def test_files_are_private(self):
        for name in ("secret.key", "secrets.json"):
            path = os.path.join(self.home.path, name)
            if osenv.is_windows():   # mode bits mean nothing there: check the ACL instead
                self.assertIsNone(osenv.windows_acl_problem(path), name)
            else:
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600, name)

    def test_detects_inside_text(self):
        found = list(self.store.find("비번은 %s 이고 끝" % SECRET))
        self.assertEqual(len(found), 1)
        label, start, end = found[0]
        self.assertEqual(label, "테스트PW")
        self.assertEqual(end - start, len(SECRET))

    def test_no_match_for_near_miss(self):
        self.assertEqual(list(self.store.find(SECRET[:-1] + "?")), [])
        self.assertEqual(list(self.store.find(SECRET.upper())), [])

    def test_finding_shows_label_not_value(self):
        findings = pipeline_for(self.home.path).inspect("x " + SECRET)
        self.assertEqual([f.type for f in findings], ["SECRET"])
        self.assertNotIn(SECRET, findings[0].masked)

    def test_hook_output_never_contains_secret(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": "비번은 %s 야" % SECRET})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("테스트PW", proc.stderr)
        self.assertNotIn(SECRET, proc.stderr + proc.stdout)
        # Without this Claude Code prints "Original prompt: <the secret>" under the block message.
        self.assertTrue(json.loads(proc.stdout)["hookSpecificOutput"]["suppressOriginalPrompt"])

    def test_too_short_rejected(self):
        with self.assertRaises(ValueError):
            self.store.add("short", "abc")

    def test_remove(self):
        self.assertEqual(self.store.remove("테스트PW"), 1)
        self.assertEqual(list(self.store.find(SECRET)), [])


if __name__ == "__main__":
    unittest.main()
