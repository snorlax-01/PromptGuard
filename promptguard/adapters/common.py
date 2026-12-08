"""Helpers shared by CLI adapters: locating the CLI and probing what it supports."""
import os
import shutil
import subprocess
import sys

from promptguard.core.interfaces import HookReply


def which(executable):
    return shutil.which(executable)


def version_of(executable):
    path = which(executable)
    if not path:
        return None
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=20)
        return (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else None
    except (OSError, subprocess.SubprocessError, IndexError):
        return None


def package_root(executable, package_dir_name):
    """Resolve an npm-installed CLI to its package directory (e.g. .../@google/gemini-cli)."""
    path = which(executable)
    if not path:
        return None
    real = os.path.realpath(path)
    cur = os.path.dirname(real)
    while cur and cur != os.path.dirname(cur):
        if os.path.basename(cur) == package_dir_name:
            return cur
        cur = os.path.dirname(cur)
    return None


def files_contain(paths, needle: bytes):
    """True if any file contains `needle`. Streams large binaries in chunks."""
    for path in paths:
        try:
            with open(path, "rb") as f:
                tail = b""
                while True:
                    chunk = f.read(1 << 20)
                    if not chunk:
                        break
                    if needle in tail + chunk:
                        return True
                    tail = chunk[-len(needle):]
        except OSError:
            continue
    return False


def walk_files(root, suffixes=(), min_size=0, path_contains=None):
    for dirpath, _, names in os.walk(root):
        for name in names:
            if suffixes and not name.endswith(suffixes):
                continue
            path = os.path.join(dirpath, name)
            # Platform tags live in directory names (e.g. .../codex-darwin-arm64/.../bin/codex).
            if path_contains and path_contains not in os.path.relpath(path, root):
                continue
            try:
                if os.path.getsize(path) >= min_size:
                    yield path
            except OSError:
                continue


def platform_tag():
    # Directory-name fragment of the platform package inside an npm-installed CLI.
    # Windows packages are named e.g. "codex-win32-x64"; unverified on a real Windows install.
    return "darwin" if sys.platform == "darwin" else "linux" if sys.platform.startswith("linux") else sys.platform


def system_message_reply(message):
    import json
    return HookReply(0, stdout=json.dumps({"systemMessage": message}, ensure_ascii=False))
