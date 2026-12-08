"""Codex CLI adapter (EXPERIMENTAL).

Assumes a Codex release with Claude-compatible command hooks (UserPromptSubmit / Stop,
JSON on stdin, exit 2 = block). Codex 0.39 has no hooks at all. The schema and file
location here are NOT verified against a hook-capable release: the install playbook
(docs/guide/installation.md, Step 3) must confirm them on the installed version and fix this adapter
if they differ.
"""
import os

from promptguard.adapters import common
from promptguard.adapters.claude import ClaudeAdapter
from promptguard.core.interfaces import PROMPT, RESPONSE, InstallSpec


class CodexAdapter(ClaudeAdapter):
    name = "codex"
    executable = "codex"
    hook_events = {"UserPromptSubmit": PROMPT, "Stop": RESPONSE}   # no file scan: Codex reads files via shell

    def settings_path(self, scope, home, project_dir):
        if scope == "user":
            return os.path.join(os.environ.get("CODEX_HOME") or os.path.join(home, ".codex"), "hooks.json")
        if scope == "project":
            return os.path.join(project_dir, ".codex", "hooks.json")
        raise ValueError("codex: '%s' scope는 v0.1에서 지원하지 않습니다 (user/project만 가능)." % scope)

    def install_spec(self, scope, command_for, home, project_dir):
        spec = super().install_spec("user", command_for, home, project_dir)
        return InstallSpec(
            path=self.settings_path(scope, home, project_dir), hooks=spec.hooks, verified=False,
            notes=["미검증 스키마입니다. 설치된 Codex 버전의 hook 문서와 비교해 파일 위치, 이벤트 이름, "
                   "기능 플래그(예: config.toml의 [features])를 확인하세요."])

    def verify(self):
        path = common.which(self.executable)
        root = common.package_root(self.executable, "codex")
        supported = None
        if root:
            binaries = common.walk_files(root, min_size=5 << 20, path_contains=common.platform_tag())
            supported = common.files_contain(binaries, b"UserPromptSubmit")
        notes = []
        if supported is False:
            notes.append("설치된 Codex에는 hook 기능이 없습니다. hook을 지원하는 버전으로 업그레이드해야 합니다 "
                         "(npm i -g @openai/codex@latest).")
        return {"installed": bool(path), "path": path, "version": common.version_of(self.executable),
                "hooks_supported": supported, "notes": notes}

    def attachments(self, event, ctx):
        return []   # @-attachment handling not verified for Codex
