"""Gemini CLI adapter.

prehook : BeforeAgent — {"decision": "deny"} (plus exit 2) stops the turn before any model call.
posthook: AfterAgent  — scans prompt_response; warns via systemMessage only if the response
          policy is "warn" (default "ignore").
Gemini sanitises the hook environment, so installed commands use absolute paths.
"""
import json
import os
import sys

from promptguard.adapters import common
from promptguard.core.interfaces import PROMPT, RESPONSE, CliAdapter, Event, HookReply, InstallSpec


class GeminiAdapter(CliAdapter):
    name = "gemini"
    executable = "gemini"
    hook_events = {"BeforeAgent": PROMPT, "AfterAgent": RESPONSE}

    def parse(self, hook, payload, ctx):
        direction = self.hook_events.get(hook)
        if direction is None:
            return None
        if direction == RESPONSE and payload.get("stop_hook_active"):
            return None
        key = "prompt" if direction == PROMPT else "prompt_response"
        text = payload.get(key)
        return Event(cli=self.name, hook=hook, direction=direction, text=text if isinstance(text, str) else "",
                     session_id=payload.get("session_id", ""), cwd=payload.get("cwd", ""), payload=payload)

    def render(self, event, outcome):
        if outcome.block:
            body = {"decision": "deny", "reason": outcome.user_message}
            return HookReply(2, stdout=json.dumps(body, ensure_ascii=False))
        if outcome.user_message:
            return common.system_message_reply(outcome.user_message)
        return HookReply(0)

    def settings_path(self, scope, home, project_dir):
        if scope == "user":
            return os.path.join(home, ".gemini", "settings.json")
        if scope == "project":
            return os.path.join(project_dir, ".gemini", "settings.json")
        if scope == "managed":
            if os.environ.get("GEMINI_CLI_SYSTEM_SETTINGS_PATH"):
                return os.environ["GEMINI_CLI_SYSTEM_SETTINGS_PATH"]
            if sys.platform == "win32":
                raise ValueError("윈도우에서는 managed 범위를 지원하지 않습니다 (user/project만 가능).")
            if sys.platform == "darwin":
                return "/Library/Application Support/GeminiCli/settings.json"
            return "/etc/gemini-cli/settings.json"
        raise ValueError("unknown scope: %s" % scope)

    def install_spec(self, scope, command_for, home, project_dir):
        hooks = {event: [{"matcher": "*", "hooks": [{"name": "promptguard-" + event, "type": "command",
                                                     "command": command_for(event), "timeout": 15000}]}]
                 for event in self.hook_events}
        notes = []
        if scope == "project":
            notes.append("Gemini는 프로젝트 hook을 신뢰한 폴더에서만 실행할 수 있습니다. 첫 실행 시 확인 창이 뜰 수 있습니다.")
        return InstallSpec(path=self.settings_path(scope, home, project_dir), hooks=hooks, notes=notes)

    def verify(self):
        path = common.which(self.executable)
        root = common.package_root(self.executable, "gemini-cli")
        supported = None
        if root:
            supported = common.files_contain(common.walk_files(root, suffixes=(".js",)), b"fireAfterAgentEvent")
        return {"installed": bool(path), "path": path, "version": common.version_of(self.executable),
                "hooks_supported": supported,
                "notes": ["BeforeAgent/AfterAgent hook 사용. settings에서 hook을 끄거나 disabled 목록에 넣으면 동작하지 않으니 doctor의 installed 상태와 함께 확인하세요."]}
