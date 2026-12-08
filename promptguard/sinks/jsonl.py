"""Local audit log. Records types and masked values only — never raw text."""
import datetime
import json
import os

from promptguard import osenv

from promptguard.core.interfaces import AuditSink


class JsonlSink(AuditSink):
    name = "jsonl"

    def _path(self):
        path = self.config.get("path", "audit.jsonl")
        return path if os.path.isabs(path) else os.path.join(self.ctx.home, path)

    def record(self, event, decision):
        path = self._path()
        osenv.make_private_dir(os.path.dirname(path))
        entry = {
            "ts": datetime.datetime.now().isoformat(timespec="seconds"),
            "cli": event.cli, "hook": event.hook, "direction": event.direction,
            "verdict": decision.verdict, "acknowledged": event.acknowledged,
            "session_id": event.session_id, "cwd": event.cwd,
            "findings": [{"type": f.type, "detector": f.detector, "masked": f.masked, "label": f.label}
                         for f in decision.findings],
        }
        if event.payload.get("path"):
            entry["file"] = event.payload["path"]
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
