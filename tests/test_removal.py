"""Full removal: uninstall from every scope, then purge local state."""
import contextlib
import io
import json
import os
import unittest

from promptguard.cli import main
from tests.helpers import TempHome


class RemovalTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TempHome()
        self.state = os.path.join(self.tmp.path, "state")      # PROMPTGUARD_HOME
        self.home = os.path.join(self.tmp.path, "home")        # user's $HOME
        self.project = os.path.join(self.tmp.path, "project")
        os.makedirs(os.path.join(self.home, ".claude"))
        self.claude_settings = os.path.join(self.home, ".claude", "settings.json")
        with open(self.claude_settings, "w") as f:
            json.dump({"model": "opus"}, f)
        self.cli("install", "--cli", "claude", "--scope", "user", "--apply")
        self.cli("install", "--cli", "gemini", "--scope", "project", "--apply")
        self.cli("secret", "add", "--label", "t", "--stdin", stdin="Synthetic-Secret-1\n")
        self.cli("hook", "claude", "UserPromptSubmit", stdin=json.dumps({"prompt": "user@example.com"}))

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *argv, stdin=""):
        common = ["--project-dir", self.project, "--home-dir", self.home]
        argv = list(argv)
        if argv[0] in ("install", "uninstall", "purge"):
            argv += common
        out, err = io.StringIO(), io.StringIO()
        import sys
        old_stdin, sys.stdin = sys.stdin, io.StringIO(stdin)
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main(["--home", self.state] + argv)
        finally:
            sys.stdin = old_stdin
        return code, out.getvalue()

    def test_purge_refuses_while_hooks_installed(self):
        code, out = self.cli("purge", "--apply")
        self.assertEqual(code, 1)
        self.assertIn("uninstall --cli all --scope all", out)
        self.assertTrue(os.path.exists(os.path.join(self.state, "secrets.json")))

    def test_uninstall_all_scopes(self):
        code, out = self.cli("uninstall", "--cli", "all", "--scope", "all")
        self.assertIn("dry-run", out)
        self.assertIn("promptguard", open(self.claude_settings).read())   # dry-run changed nothing
        code, out = self.cli("uninstall", "--cli", "all", "--scope", "all", "--apply")
        self.assertEqual(code, 0)
        with open(self.claude_settings) as f:
            self.assertEqual(json.load(f), {"model": "opus"})
        with open(os.path.join(self.project, ".gemini", "settings.json")) as f:
            self.assertEqual(json.load(f), {})   # file we created stays valid JSON

    def test_full_removal_sequence(self):
        self.cli("uninstall", "--cli", "all", "--scope", "all", "--apply")
        code, out = self.cli("purge")
        self.assertIn("dry-run", out)
        self.assertTrue(os.path.exists(os.path.join(self.state, "secret.key")))
        code, out = self.cli("purge", "--apply")
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.state))
        # settings backups are kept unless --backups
        backups = [n for n in os.listdir(os.path.join(self.home, ".claude")) if ".bak-promptguard-" in n]
        self.assertTrue(backups)

    def test_purge_backups(self):
        self.cli("uninstall", "--cli", "all", "--scope", "all", "--apply")
        self.cli("purge", "--backups", "--apply")
        backups = [n for n in os.listdir(os.path.join(self.home, ".claude")) if ".bak-promptguard-" in n]
        self.assertEqual(backups, [])

    def test_uninstall_works_with_broken_plugin(self):
        with open(os.path.join(self.state, "config.json"), "w") as f:
            json.dump({"plugins": ["promptguard_missing_plugin"]}, f)
        code, out = self.cli("uninstall", "--cli", "all", "--scope", "all", "--apply")
        self.assertIn("기본 어댑터만", out)
        with open(self.claude_settings) as f:
            self.assertEqual(json.load(f), {"model": "opus"})


if __name__ == "__main__":
    unittest.main()
