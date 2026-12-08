import json
import os
import shlex
import unittest

from promptguard import installer
from promptguard.adapters.claude import ClaudeAdapter
from promptguard.adapters.codex import CodexAdapter
from promptguard.adapters.gemini import GeminiAdapter
from tests.helpers import TempHome


class InstallerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TempHome()
        self.home = os.path.join(self.tmp.path, "home")
        self.project = os.path.join(self.tmp.path, "project")
        os.makedirs(os.path.join(self.home, ".claude"))
        self.settings = os.path.join(self.home, ".claude", "settings.json")
        self.existing = {
            "model": "opus",
            "hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "echo mine"}]}],
                      "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "lint"}]}]},
        }
        with open(self.settings, "w") as f:
            json.dump(self.existing, f)

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, path=None):
        with open(path or self.settings) as f:
            return json.load(f)

    def test_dry_run_does_not_write(self):
        res = installer.install(ClaudeAdapter(), "user", self.home, self.project)
        self.assertTrue(res["changed"])
        self.assertFalse(res["applied"])
        self.assertIn("UserPromptSubmit", res["diff"])
        self.assertEqual(self.load(), self.existing)

    def test_apply_merges_and_backs_up(self):
        res = installer.install(ClaudeAdapter(), "user", self.home, self.project, apply=True)
        self.assertTrue(os.path.exists(res["backup"]))
        data = self.load()
        self.assertEqual(data["model"], "opus")
        pre = data["hooks"]["PreToolUse"]
        self.assertEqual(pre[:len(self.existing["hooks"]["PreToolUse"])], self.existing["hooks"]["PreToolUse"])
        self.assertTrue(any(e.get("matcher") == "Read" and " hook claude PreToolUse" in e["hooks"][0]["command"]
                            for e in pre))
        commands = [h["command"] for e in data["hooks"]["UserPromptSubmit"] for h in e["hooks"]]
        self.assertIn("echo mine", commands)
        self.assertTrue(any(" hook claude UserPromptSubmit" in c for c in commands))
        self.assertIn("Stop", data["hooks"])
        self.assertTrue(installer.is_installed(ClaudeAdapter(), "user", self.home, self.project))

    def test_idempotent(self):
        installer.install(ClaudeAdapter(), "user", self.home, self.project, apply=True)
        first = self.load()
        res = installer.install(ClaudeAdapter(), "user", self.home, self.project, apply=True)
        self.assertFalse(res["changed"])
        self.assertEqual(self.load(), first)

    def test_uninstall_restores_original(self):
        installer.install(ClaudeAdapter(), "user", self.home, self.project, apply=True)
        installer.uninstall(ClaudeAdapter(), "user", self.home, self.project, apply=True)
        self.assertEqual(self.load(), self.existing)

    def test_gemini_project_scope_new_file(self):
        res = installer.install(GeminiAdapter(), "project", self.home, self.project, apply=True)
        self.assertIsNone(res["backup"])
        data = self.load(os.path.join(self.project, ".gemini", "settings.json"))
        self.assertEqual(set(data["hooks"]), {"BeforeAgent", "AfterAgent"})
        self.assertEqual(data["hooks"]["BeforeAgent"][0]["hooks"][0]["timeout"], 15000)

    def test_codex_marked_unverified_and_no_managed(self):
        res = installer.install(CodexAdapter(), "user", self.home, self.project)
        self.assertFalse(res["verified"])
        with self.assertRaises(ValueError):
            installer.install(CodexAdapter(), "managed", self.home, self.project)

    def test_command_uses_absolute_interpreter_and_entry(self):
        command = installer.hook_command("claude")("UserPromptSubmit")
        # POSIX: shell-quoted. Windows: double quotes and forward slashes, also valid for shlex.
        interpreter, entry = shlex.split(command)[:2]
        self.assertTrue(os.path.isabs(interpreter))
        self.assertEqual(os.path.normpath(entry), os.path.normpath(installer.ENTRY))


class WalkFilesTest(unittest.TestCase):
    def test_platform_tag_matches_directory_not_only_file_name(self):
        from promptguard.adapters import common
        tmp = TempHome()
        try:
            d = os.path.join(tmp.path, "node_modules", "codex-darwin-arm64", "bin")
            os.makedirs(d)
            with open(os.path.join(d, "codex"), "wb") as f:
                f.write(b"x" * 10 + b"UserPromptSubmit")
            found = list(common.walk_files(tmp.path, path_contains="darwin"))
            self.assertEqual([os.path.basename(p) for p in found], ["codex"])
            self.assertTrue(common.files_contain(found, b"UserPromptSubmit"))
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
