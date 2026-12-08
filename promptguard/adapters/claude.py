"""Claude Code adapter.

prehook : UserPromptSubmit — exit 2 blocks the prompt; stderr is shown to the user only.
          With file_scan, files attached as `@path` are scanned here too.
file    : PreToolUse(Read) — with file_scan, the file is scanned before the Read tool runs and the
          call is denied ({"permissionDecision": "deny"}). The reason the model sees has types and
          counts only; the masked details go to the user via systemMessage.
posthook: Stop — scans the final assistant text; warns via systemMessage only if the response
          policy is "warn" (default "ignore"). It is the attachment point for v0.2 restore.
"""
import json
import os
import re
import sys

from promptguard.adapters import common
from promptguard.core import files
from promptguard.core.interfaces import FILE, PROMPT, RESPONSE, CliAdapter, Event, HookReply, InstallSpec


def _text_blocks(content):
    if isinstance(content, str):
        return [content]
    if isinstance(content, list):
        return [b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text"]
    return []


# `@path`, `@"path with spaces"`, optionally `#L10-20`; must start the prompt or follow whitespace
# so that e-mail addresses (user@example.com) are not mistaken for attachments.
_ATTACH = re.compile(r'(?:(?<=\s)|^)@(?:"([^"]+)"|([^\s"]+))')
_LINE_SUFFIX = re.compile(r"#L?\d+(?:-L?\d+)?$")
_TRAILING = ".,;:!?)]}'\""


def attached_paths(prompt, cwd):
    paths = []
    for m in _ATTACH.finditer(prompt or ""):
        raw = _LINE_SUFFIX.sub("", m.group(1) or m.group(2))
        for candidate in (raw, raw.rstrip(_TRAILING)):
            path = os.path.expanduser(candidate)
            if not os.path.isabs(path):
                path = os.path.join(cwd or os.getcwd(), path)
            if os.path.isfile(path):
                path = os.path.realpath(path)
                if path not in paths:
                    paths.append(path)
                break
    return paths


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
    hook_events = {"UserPromptSubmit": PROMPT, "Stop": RESPONSE, "PreToolUse": FILE}
    read_tools = ("Read",)

    def parse(self, hook, payload, ctx):
        direction = self.hook_events.get(hook)
        if direction is None:
            return None
        if direction == FILE:
            if payload.get("tool_name") not in self.read_tools or not files.enabled(ctx, "read_tool"):
                return None
            path = (payload.get("tool_input") or {}).get("file_path")
            if not path or not os.path.isfile(path):
                return None
            return files.file_event(self.name, hook, path, ctx, source="read_tool",
                                    session_id=payload.get("session_id", ""), cwd=payload.get("cwd", ""))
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

    def attachments(self, event, ctx):
        if not files.enabled(ctx, "attachments"):
            return []
        return attached_paths(event.text, event.cwd)

    def render(self, event, outcome):
        if event.direction == FILE and event.hook == "PreToolUse":
            if not outcome.block:
                return common.system_message_reply(outcome.user_message) if outcome.user_message else HookReply(0)
            body = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": outcome.model_context or outcome.user_message},
                    "systemMessage": outcome.user_message}
            return HookReply(0, stdout=json.dumps(body, ensure_ascii=False))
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
        hooks = {}
        for event, direction in self.hook_events.items():
            entry = {"hooks": [{"type": "command", "command": command_for(event), "timeout": 15}]}
            if direction == FILE:
                entry["matcher"] = "|".join(self.read_tools)
            hooks[event] = [entry]
        notes = []
        if scope == "managed":
            notes.append("managed-settings.json은 사용자가 덮어쓸 수 없습니다. 관리자 권한으로 배포하세요.")
        return InstallSpec(path=self.settings_path(scope, home, project_dir), hooks=hooks, notes=notes)

    def verify(self):
        path = common.which(self.executable)
        return {"installed": bool(path), "path": path, "version": common.version_of(self.executable),
                "hooks_supported": bool(path),
                "notes": ["UserPromptSubmit/Stop/PreToolUse(Read) hook 사용. PreToolUse는 file_scan을 켰을 때만 검사합니다. posthook은 기본 비활성(ignore)이며 v0.2 복원 단계의 연결 지점입니다."]}
