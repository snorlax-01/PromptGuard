"""Claude Code adapter.

prehook : UserPromptSubmit — exit 2 blocks the prompt; stderr is shown to the user only.
posthook: Stop — scans the final assistant text; warns via systemMessage only if the response
          policy is "warn" (default "ignore"). It is the attachment point for v0.2 restore.
"""
import json
import os
import sys

from promptguard.adapters import common
from promptguard.core.interfaces import PROMPT, RESPONSE, CliAdapter, Event, HookReply, InstallSpec


def _text_blocks(content):
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return []


def last_assistant_text(transcript_path):
    """Assistant text produced since the last real user prompt in a Claude Code transcript."""
    if not transcript_path or not os.path.isfile(transcript_path):
        return ""
    texts = []
    with open(transcript_path, encoding="utf-8") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            message = entry.get("message") or {}
            if entry.get("type") == "user" and _text_blocks(message.get("content")):
                texts = []
            elif entry.get("type") == "assistant":
                texts.extend(_text_blocks(message.get("content")))
    return "\n".join(t for t in texts if t)


# On a blocked prompt Claude Code appends "Original prompt: <text>" to the block message,
# which would print the very secret that was just blocked. This JSON (read on stdout even
# with exit 2) turns that off. Exit 2 stays the blocking signal, so a hook that fails to
# print it still blocks.
SUPPRESS_ORIGINAL_PROMPT = json.dumps(
    {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True}}) + "\n"


class ClaudeAdapter(CliAdapter):
    name = "claude"
    executable = "claude"
    hook_events = {"UserPromptSubmit": PROMPT, "Stop": RESPONSE}

    def parse(self, hook, payload, ctx):
        direction = self.hook_events.get(hook)
        if direction is None:
            return None
        if direction == PROMPT:
            text = payload.get("prompt") or ""
        else:
            if payload.get("stop_hook_active"):
                return None
            text = payload.get("last_assistant_message")
            if not isinstance(text, str):
                text = last_assistant_text(payload.get("transcript_path"))
        return Event(cli=self.name, hook=hook, direction=direction, text=text,
                     session_id=payload.get("session_id", ""), cwd=payload.get("cwd", ""), payload=payload)

    def render(self, event, outcome):
        if outcome.block:
            stdout = SUPPRESS_ORIGINAL_PROMPT if event.direction == PROMPT else ""
            return HookReply(2, stdout=stdout, stderr=outcome.user_message + "\n")
        if outcome.user_message or outcome.model_context:
            body = {}
            if outcome.user_message:
                body["systemMessage"] = outcome.user_message
            if outcome.model_context and event.direction == PROMPT:
                body["hookSpecificOutput"] = {"hookEventName": "UserPromptSubmit",
                                              "additionalContext": outcome.model_context}
            return HookReply(0, stdout=json.dumps(body, ensure_ascii=False))
        return HookReply(0)

    def settings_path(self, scope, home, project_dir):
        if scope == "user":
            return os.path.join(home, ".claude", "settings.json")
        if scope == "project":
            return os.path.join(project_dir, ".claude", "settings.json")
        if scope == "managed":
            if sys.platform == "win32":
                raise ValueError("윈도우에서는 managed 범위를 지원하지 않습니다 (user/project만 가능).")
            if sys.platform == "darwin":
                return "/Library/Application Support/ClaudeCode/managed-settings.json"
            return "/etc/claude-code/managed-settings.json"
        raise ValueError("unknown scope: %s" % scope)

    def install_spec(self, scope, command_for, home, project_dir):
        hooks = {event: [{"hooks": [{"type": "command", "command": command_for(event), "timeout": 15}]}]
                 for event in self.hook_events}
        notes = []
        if scope == "managed":
            notes.append("managed-settings.json은 사용자가 덮어쓸 수 없습니다. 관리자 권한으로 배포하세요.")
        return InstallSpec(path=self.settings_path(scope, home, project_dir), hooks=hooks, notes=notes)

    def verify(self):
        path = common.which(self.executable)
        return {"installed": bool(path), "path": path, "version": common.version_of(self.executable),
                "hooks_supported": bool(path),
                "notes": ["UserPromptSubmit/Stop hook 사용. posthook은 기본 비활성(ignore)이며 v0.2 복원 단계의 연결 지점입니다."]}
