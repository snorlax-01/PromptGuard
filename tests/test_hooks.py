"""End-to-end hook behaviour per CLI, run as a subprocess exactly like the CLIs do."""
import json
import os
import unittest

from tests.helpers import TempHome, run_hook

PII_PROMPT = "고객 user@example.com 에게 보낼 메일 초안 써줘"
CLEAN_PROMPT = "파이썬으로 피보나치 함수 써줘"
WARN_RESPONSES = {"policy": {"response": {"on_detect": "warn"}}}


class ClaudeHookTest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome()

    def tearDown(self):
        self.home.cleanup()

    def test_pii_prompt_blocked(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": PII_PROMPT})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("차단", proc.stderr)
        self.assertNotIn("user@example.com", proc.stderr)
        self.assert_original_prompt_suppressed(proc)

    def assert_original_prompt_suppressed(self, proc):
        """Claude Code echoes "Original prompt: <text>" under a block message unless told not to."""
        body = json.loads(proc.stdout)
        self.assertEqual(body, {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                       "suppressOriginalPrompt": True}})

    def test_clean_prompt_passes_silently(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": CLEAN_PROMPT})
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_stop_is_silent_and_unaudited_by_default(self):
        proc = run_hook(self.home.path, "claude", "Stop", {"last_assistant_message": "수신: user@example.com"})
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))
        self.assertFalse(os.path.exists(os.path.join(self.home.path, "audit.jsonl")))


class ResponseWarnPolicyTest(unittest.TestCase):
    """Response scanning is opt-in (e.g. via managed config)."""

    def setUp(self):
        self.home = TempHome(config=WARN_RESPONSES)

    def tearDown(self):
        self.home.cleanup()

    def test_stop_warns_from_last_assistant_message(self):
        proc = run_hook(self.home.path, "claude", "Stop", {"last_assistant_message": "수신: user@example.com"})
        self.assertEqual(proc.returncode, 0)
        self.assertIn("모델 응답", json.loads(proc.stdout)["systemMessage"])

    def test_gemini_after_agent_warns(self):
        proc = run_hook(self.home.path, "gemini", "AfterAgent",
                        {"prompt": "x", "prompt_response": "번호는 010-1234-5678"})
        self.assertIn("systemMessage", json.loads(proc.stdout))

    def test_stop_reads_transcript(self):
        path = os.path.join(self.home.path, "t.jsonl")
        lines = [
            {"type": "user", "message": {"content": "이전 질문"}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "old 010-1111-2222"}]}},
            {"type": "user", "message": {"content": "새 질문"}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "x", "input": {}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "새 답 user@example.com"}]}},
        ]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(x) for x in lines))
        proc = run_hook(self.home.path, "claude", "Stop", {"transcript_path": path})
        message = json.loads(proc.stdout)["systemMessage"]
        self.assertIn("EMAIL", message)
        self.assertNotIn("PHONE", message)   # previous turn is not re-reported

    def test_stop_hook_active_is_ignored(self):
        proc = run_hook(self.home.path, "claude", "Stop",
                        {"stop_hook_active": True, "last_assistant_message": "user@example.com"})
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    def test_audit_records_masked_only(self):
        run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": PII_PROMPT, "session_id": "s1"})
        with open(os.path.join(self.home.path, "audit.jsonl"), encoding="utf-8") as f:
            entry = json.loads(f.readline())
        self.assertEqual((entry["verdict"], entry["session_id"]), ("block", "s1"))
        self.assertNotIn("user@example.com", json.dumps(entry))


class AckPolicyTest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome(config={"policy": {"prompt": {"on_detect": "allow_with_ack"}}})

    def tearDown(self):
        self.home.cleanup()

    def test_without_ack_blocked_with_ack_option(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": PII_PROMPT})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("[pii-ok]", proc.stderr)

    def test_with_ack_allowed_and_noted(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": "[pii-ok] " + PII_PROMPT})
        self.assertEqual(proc.returncode, 0)
        self.assertIn("승인", json.loads(proc.stdout)["systemMessage"])
        context = json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("[pii-ok]", context)
        self.assertNotIn("user@example.com", context)

    def test_block_message_offers_ack(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": PII_PROMPT})
        self.assertIn("맨 앞에 [pii-ok] 를 붙여", proc.stderr)

    def test_ack_cannot_override_strict_types(self):
        proc = run_hook(self.home.path, "claude", "UserPromptSubmit", {"prompt": "[pii-ok] 주민번호 900101-1234567"})
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("[pii-ok] 를 붙여", proc.stderr)


class GeminiHookTest(unittest.TestCase):
    def setUp(self):
        self.home = TempHome()

    def tearDown(self):
        self.home.cleanup()

    def test_before_agent_denies(self):
        proc = run_hook(self.home.path, "gemini", "BeforeAgent", {"prompt": PII_PROMPT})
        body = json.loads(proc.stdout)
        self.assertEqual(body["decision"], "deny")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("user@example.com", proc.stdout)

    def test_after_agent_silent_by_default(self):
        proc = run_hook(self.home.path, "gemini", "AfterAgent",
                        {"prompt": "x", "prompt_response": "번호는 010-1234-5678"})
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    def test_clean(self):
        proc = run_hook(self.home.path, "gemini", "BeforeAgent", {"prompt": CLEAN_PROMPT})
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))


class CodexHookTest(unittest.TestCase):
    def test_same_contract_as_claude(self):
        home = TempHome()
        try:
            proc = run_hook(home.path, "codex", "UserPromptSubmit", {"prompt": PII_PROMPT})
            self.assertEqual(proc.returncode, 2)
        finally:
            home.cleanup()


class FailClosedTest(unittest.TestCase):
    def test_broken_plugin_blocks_prompt(self):
        home = TempHome(config={"plugins": ["promptguard_missing_plugin"]})
        try:
            proc = run_hook(home.path, "claude", "UserPromptSubmit", {"prompt": CLEAN_PROMPT})
            self.assertEqual(proc.returncode, 2)
            self.assertIn("fail-closed", proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["hookSpecificOutput"]["suppressOriginalPrompt"])
            gem = run_hook(home.path, "gemini", "BeforeAgent", {"prompt": CLEAN_PROMPT})
            self.assertEqual(gem.returncode, 2)
        finally:
            home.cleanup()

    def test_broken_plugin_does_not_block_response(self):
        home = TempHome(config={"plugins": ["promptguard_missing_plugin"]})
        try:
            proc = run_hook(home.path, "claude", "Stop", {"last_assistant_message": "hi"})
            self.assertEqual(proc.returncode, 0)
        finally:
            home.cleanup()

    def test_fail_open_when_configured(self):
        home = TempHome(config={"fail_mode": "open", "detectors": {"broken": {"type": "nope"}}})
        try:
            proc = run_hook(home.path, "claude", "UserPromptSubmit", {"prompt": CLEAN_PROMPT})
            self.assertEqual(proc.returncode, 0)
        finally:
            home.cleanup()


if __name__ == "__main__":
    unittest.main()
