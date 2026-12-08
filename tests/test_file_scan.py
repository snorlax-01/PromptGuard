"""Opt-in file scan: `@file` attachments and Claude Code's Read tool (PreToolUse). Synthetic data only."""
import json
import os
import tempfile
import unittest

from promptguard.adapters.claude import attached_paths
from tests.helpers import TempHome, run_hook

PII_TEXT = "고객 메모\n연락처 user@example.com\n"
ON = {"file_scan": {"enabled": True}}


class Workspace:
    def __init__(self):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix="promptguard-ws-"))

    def write(self, name, content, mode="w"):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
            f.write(content)
        return path


class AttachedPathsTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.memo = self.ws.write("memo.txt", PII_TEXT)
        self.spaced = self.ws.write("a b.txt", PII_TEXT)
        os.makedirs(os.path.join(self.ws.dir, "dir"))

    def test_forms(self):
        cwd = self.ws.dir
        self.assertEqual(attached_paths("@memo.txt 요약해줘", cwd), [self.memo])
        self.assertEqual(attached_paths("이거 봐 @memo.txt, 그리고", cwd), [self.memo])
        self.assertEqual(attached_paths("@memo.txt#L1-2", cwd), [self.memo])
        self.assertEqual(attached_paths('@"a b.txt" 봐', cwd), [self.spaced])
        self.assertEqual(attached_paths("@%s" % self.memo, "/"), [self.memo])
        self.assertEqual(attached_paths("@memo.txt @memo.txt", cwd), [self.memo])

    def test_non_files_ignored(self):
        cwd = self.ws.dir
        self.assertEqual(attached_paths("메일 user@memo.txt 로", cwd), [])   # e-mail-like, not an attachment
        self.assertEqual(attached_paths("@missing.txt @dir", cwd), [])


class FileScanHookTest(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.memo = self.ws.write("memo.txt", PII_TEXT)
        self.clean = self.ws.write("clean.txt", "평범한 문서입니다.\n")

    def _home(self, config=ON):
        home = TempHome(config)
        self.addCleanup(home.cleanup)
        return home.path

    def prompt(self, home, text):
        return run_hook(home, "claude", "UserPromptSubmit", {"prompt": text, "cwd": self.ws.dir, "session_id": "s"})

    def read(self, home, path, tool="Read"):
        return run_hook(home, "claude", "PreToolUse",
                        {"tool_name": tool, "tool_input": {"file_path": path}, "cwd": self.ws.dir, "session_id": "s"})

    # --- off by default -------------------------------------------------
    def test_off_by_default(self):
        home = self._home(config=None)
        self.assertEqual(self.prompt(home, "@memo.txt 요약해줘").returncode, 0)
        proc = self.read(home, self.memo)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    # --- attachments ----------------------------------------------------
    def test_attachment_with_pii_blocks_prompt(self):
        proc = self.prompt(self._home(), "@memo.txt 요약해줘")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("첨부한 파일", proc.stderr)
        self.assertIn(self.memo, proc.stderr)
        self.assertIn("2번째 줄", proc.stderr)
        self.assertNotIn("user@example.com", proc.stderr)

    def test_clean_attachment_passes(self):
        self.assertEqual(self.prompt(self._home(), "@clean.txt 요약해줘").returncode, 0)

    def test_prompt_and_attachment_reported_together(self):
        proc = self.prompt(self._home(), "010-0000-1234 로 연락. @memo.txt")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("프롬프트에서", proc.stderr)
        self.assertIn("첨부한 파일", proc.stderr)

    def test_ack_marker_does_not_release_attachment(self):
        home = self._home({"file_scan": {"enabled": True},
                           "policy": {"prompt": {"on_detect": "allow_with_ack"}}})
        self.assertEqual(self.prompt(home, "[pii-ok] @memo.txt").returncode, 2)

    def test_attachments_can_be_turned_off_alone(self):
        home = self._home({"file_scan": {"enabled": True, "attachments": False}})
        self.assertEqual(self.prompt(home, "@memo.txt").returncode, 0)

    # --- Read tool ------------------------------------------------------
    def test_read_tool_denied_before_reading(self):
        home = self._home()
        proc = self.read(home, self.memo)
        self.assertEqual(proc.returncode, 0)
        out = json.loads(proc.stdout)
        hso = out["hookSpecificOutput"]
        self.assertEqual((hso["hookEventName"], hso["permissionDecision"]), ("PreToolUse", "deny"))
        reason = hso["permissionDecisionReason"]
        self.assertIn("EMAIL 1건", reason)
        self.assertIn("Bash", reason)                   # tells the model not to work around it
        self.assertNotIn("example.com", reason)         # model sees types/counts only
        self.assertIn("us", out["systemMessage"])       # user sees the masked value
        self.assertNotIn("user@example.com", proc.stdout)
        with open(os.path.join(home, "audit.jsonl"), encoding="utf-8") as f:
            entry = json.loads(f.readlines()[-1])
        self.assertEqual((entry["direction"], entry["file"]), ("file", self.memo))

    def test_read_tool_clean_file_allowed(self):
        proc = self.read(self._home(), self.clean)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    def test_other_tools_and_binaries_ignored(self):
        home = self._home()
        self.assertEqual(self.read(home, self.memo, tool="Grep").stdout, "")
        binary = self.ws.write("img.png", b"\x89PNG\0\0user@example.com", mode="wb")
        self.assertEqual(self.read(home, binary).stdout, "")

    def test_registered_secret_in_file(self):
        from promptguard.secrets_store import SecretStore
        home = self._home()
        SecretStore(home).add("테스트키", "Synthetic-File-7")
        path = self.ws.write("conf.ini", "password = Synthetic-File-7\n")
        out = json.loads(self.read(home, path).stdout)
        self.assertIn("SECRET 1건", out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertNotIn("Synthetic-File-7", json.dumps(out, ensure_ascii=False))

    def test_only_head_scanned_when_large(self):
        home = self._home({"file_scan": {"enabled": True, "max_bytes": 100}})
        path = self.ws.write("big.txt", "x" * 200 + "\nuser@example.com\n")
        self.assertEqual(self.read(home, path).stdout, "")

    def test_broken_config_fails_closed_for_read(self):
        home = self._home()
        with open(os.path.join(home, "config.json"), "w") as f:
            f.write("{broken")
        proc = self.read(home, self.clean)
        # config cannot even be loaded -> no adapter to format a reply; exit 2 also blocks PreToolUse
        self.assertEqual(proc.returncode, 2)
        self.assertIn("fail-closed", proc.stderr)
