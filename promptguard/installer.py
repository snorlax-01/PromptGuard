"""Merges adapter InstallSpecs into CLI settings files.

- Our entries are recognised by "promptguard ... hook" in the command, so install is idempotent
  and uninstall removes only what we added.
- Dry-run by default (returns a diff); apply writes atomically after a timestamped backup.
"""
import datetime
import difflib
import json
import os
import shlex
import shutil
import sys

from promptguard import osenv
from promptguard.core.config import REPO_ROOT

HOOK_SUBCOMMAND = "hook"
ENTRY = os.path.join(REPO_ROOT, "bin", "promptguard")


# cmd.exe expands %VAR% and (with delayed expansion) !VAR! even inside double quotes; Git Bash
# expands $VAR, $(...) and `...` inside double quotes; and a double quote cannot be escaped
# portably across cmd and bash. Paths containing any of these are rejected.
_WINDOWS_UNSAFE = ('"', "%", "!", "$", "`")


def _windows_quote(path):
    """Double quotes + forward slashes: runs unchanged under cmd.exe and Git Bash."""
    bad = [c for c in _WINDOWS_UNSAFE if c in path]
    if bad:
        raise ValueError("경로에 hook 명령으로 안전하게 쓸 수 없는 문자(%s)가 있습니다: %s\n"
                         "PromptGuard 저장소·Python·--home 을 이 문자가 없는 경로로 옮기세요." % (" ".join(bad), path))
    return '"%s"' % path.replace("\\", "/")


def windows_python_warning(executable):
    """Python under WindowsApps is either the Store 'python3' alias stub or a Store install
    reached through an app-execution alias. Both may fail when a CLI runs the hook, and a
    failing hook lets prompts through, so the install result carries a warning."""
    if osenv.is_windows() and "\\windowsapps\\" in executable.lower().replace("/", "\\"):
        return ("현재 Python(%s)은 WindowsApps 경로입니다. CLI가 hook을 실행할 때 동작하지 않을 수 있어 "
                "python.org 설치본을 권장합니다. 설치 후 scripts/verify-windows.ps1 로 반드시 확인하세요." % executable)
    return None


def hook_command(cli, home=None):
    paths = [sys.executable, ENTRY] + (["--home", home] if home else [])
    if osenv.is_windows():
        quoted = [p if p == "--home" else _windows_quote(p) for p in paths]
    else:
        quoted = [shlex.quote(p) for p in paths]
    prefix = " ".join(quoted + [HOOK_SUBCOMMAND, cli])
    return lambda event: "%s %s" % (prefix, event)


class SettingsError(Exception):
    """A settings file exists but cannot be read or parsed. Deliberately not a ValueError,
    which callers use for "scope not supported": an unreadable file must never look like
    "nothing installed"."""


def _is_our_hook(h):
    command = str(h.get("command", "")) if isinstance(h, dict) else ""
    return "promptguard" in command and " %s " % HOOK_SUBCOMMAND in command


def _is_ours(entry):
    hooks = entry.get("hooks", [])
    return isinstance(hooks, list) and any(_is_our_hook(h) for h in hooks)


def _load(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        data = json.loads(text) if text.strip() else {}
    except (OSError, ValueError) as exc:
        raise SettingsError("설정 파일을 읽을 수 없습니다: %s (%s: %s)" % (path, type(exc).__name__, exc))
    if not isinstance(data, dict):
        raise SettingsError("설정 파일 최상위가 JSON 객체가 아닙니다: %s" % path)
    return data


def _dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def strip_ours(settings):
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return settings
    for event in list(hooks):
        if not isinstance(hooks[event], list):
            continue
        kept = []
        for e in hooks[event]:
            if not (isinstance(e, dict) and _is_ours(e)):
                kept.append(e)
                continue
            # Remove only our commands; other commands sharing the entry stay.
            others = [h for h in e["hooks"] if not _is_our_hook(h)]
            if others:
                kept.append(dict(e, hooks=others))
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if not hooks:
        del settings["hooks"]
    return settings


def merged(settings, spec):
    settings = strip_ours(json.loads(json.dumps(settings)))
    hooks = settings.setdefault("hooks", {})
    for event, entries in spec.hooks.items():
        hooks.setdefault(event, []).extend(entries)
    return settings


def plan(path, new_settings):
    before = _dump(_load(path)) if os.path.exists(path) else ""
    # An existing file stays valid JSON ("{}") even when only our hooks were in it.
    after = _dump(new_settings) if new_settings or os.path.exists(path) else ""
    diff = "".join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                        fromfile=path + " (현재)", tofile=path + " (변경 후)"))
    return before, after, diff


def write(path, content):
    """Back up then write atomically. Returns the backup path (or None for a new file)."""
    backup = None
    if os.path.exists(path):
        # Microseconds plus a counter: back-to-back writes must never overwrite an earlier backup.
        stamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S%f")
        backup, n = "%s.bak-promptguard-%s" % (path, stamp), 1
        while os.path.exists(backup):
            backup, n = "%s.bak-promptguard-%s-%d" % (path, stamp, n), n + 1
        shutil.copy2(path, backup)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp-promptguard"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(content)
    if os.path.exists(path):
        shutil.copymode(path, tmp)
    os.replace(tmp, path)
    return backup


def install(adapter, scope, home, project_dir, promptguard_home=None, apply=False):
    spec = adapter.install_spec(scope, hook_command(adapter.name, promptguard_home), home, project_dir)
    warning = windows_python_warning(sys.executable)
    if warning:
        spec.notes.append(warning)
    new_settings = merged(_load(spec.path), spec)
    return _finish(spec.path, new_settings, apply, spec)


def uninstall(adapter, scope, home, project_dir, apply=False):
    path = adapter.settings_path(scope, home, project_dir)
    new_settings = strip_ours(_load(path))
    return _finish(path, new_settings, apply, None)


def has_any(adapter, scope, home, project_dir):
    """True if any of our hook entries exist in that scope (even a partial install).
    Raises SettingsError if the settings file exists but is unreadable."""
    try:
        path = adapter.settings_path(scope, home, project_dir)
    except ValueError:      # scope not supported by this CLI: nothing can be installed there
        return False
    hooks = _load(path).get("hooks", {})
    if not isinstance(hooks, dict):
        return False
    return any(isinstance(e, dict) and _is_ours(e)
               for entries in hooks.values() if isinstance(entries, list) for e in entries)


def is_installed(adapter, scope, home, project_dir):
    try:
        path = adapter.settings_path(scope, home, project_dir)
        hooks = _load(path).get("hooks", {})
    except (ValueError, OSError, SettingsError):
        return False
    return all(any(isinstance(e, dict) and _is_ours(e) for e in hooks.get(event, []))
               for event in adapter.hook_events)


def _finish(path, new_settings, apply, spec):
    before, after, diff = plan(path, new_settings)
    result = {"path": path, "changed": before != after, "diff": diff, "applied": False, "backup": None,
              "notes": spec.notes if spec else [], "verified": spec.verified if spec else True}
    if apply and result["changed"]:
        try:
            result["backup"] = write(path, after)
        except PermissionError:
            raise PermissionError("%s 에 쓸 권한이 없습니다. managed 범위는 %s으로 실행하세요."
                                  % (path, osenv.admin_hint()))
        result["applied"] = True
    return result
