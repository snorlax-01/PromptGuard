"""File scanning (opt-in, config "file_scan"): read a file the model is about to see.

Covers two paths into the model context that the prompt hook alone misses:
  - attachments: files the user references in the prompt (`@path`), read by the prompt hook
  - read_tool:   files the agent opens with its file-read tool, checked before the read

Binary files (NUL byte near the start) are skipped. Only the first `max_bytes` are scanned.
"""
import os

from promptguard.core.interfaces import FILE, Event

DEFAULT_MAX_BYTES = 2_000_000


def settings(ctx):
    cfg = ctx.config.get("file_scan", {}) or {}
    return {"enabled": bool(cfg.get("enabled", False)),
            "attachments": bool(cfg.get("attachments", True)),
            "read_tool": bool(cfg.get("read_tool", True)),
            "max_bytes": int(cfg.get("max_bytes", DEFAULT_MAX_BYTES))}


def enabled(ctx, part):
    s = settings(ctx)
    return s["enabled"] and s[part]


def read_text(path, max_bytes):
    """Return (text, truncated) or (None, reason) when the file is not scannable text."""
    try:
        with open(path, "rb") as f:
            data = f.read(max_bytes + 1)
    except OSError as exc:
        return None, "unreadable: %s" % type(exc).__name__
    if b"\0" in data[:8192]:
        return None, "binary"
    truncated = len(data) > max_bytes
    return data[:max_bytes].decode("utf-8", errors="replace"), truncated


def file_event(cli, hook, path, ctx, source, session_id="", cwd="", acknowledged=False):
    """Build a FILE event for `path`, or None if the file cannot be scanned as text."""
    text, info = read_text(path, settings(ctx)["max_bytes"])
    if text is None:
        return None
    return Event(cli=cli, hook=hook, direction=FILE, text=text, session_id=session_id, cwd=cwd,
                 acknowledged=acknowledged,
                 payload={"path": os.path.abspath(path), "source": source, "truncated": info})
