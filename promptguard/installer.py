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

from promptguard.core.config import REPO_ROOT

HOOK_SUBCOMMAND = "hook"
ENTRY = os.path.join(REPO_ROOT, "bin", "promptguard")


def hook_command(cli, home=None):
    parts = [sys.executable, ENTRY]
    if home:
        parts += ["--home", home]
    parts += [HOOK_SUBCOMMAND, cli]
    prefix = " ".join(shlex.quote(p) for p in parts)
    return lambda event: "%s %s" % (prefix, event)


def _is_ours(entry):
    return any("promptguard" in str(h.get("command", "")) and " %s " % HOOK_SUBCOMMAND in str(h.get("command", ""))
               for h in entry.get("hooks", []))


def _load(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return json.loads(text) if text.strip() else {}


def _dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def strip_ours(settings):
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return settings
    for event in list(hooks):
        if not isinstance(hooks[event], list):
            continue
        kept = [e for e in hooks[event] if not (isinstance(e, dict) and _is_ours(e))]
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
        backup = "%s.bak-promptguard-%s" % (path, datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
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
    new_settings = merged(_load(spec.path), spec)
    return _finish(spec.path, new_settings, apply, spec)


def uninstall(adapter, scope, home, project_dir, apply=False):
    path = adapter.settings_path(scope, home, project_dir)
    new_settings = strip_ours(_load(path))
    return _finish(path, new_settings, apply, None)


def has_any(adapter, scope, home, project_dir):
    """True if any of our hook entries exist in that scope (even a partial install)."""
    try:
        hooks = _load(adapter.settings_path(scope, home, project_dir)).get("hooks", {})
    except (ValueError, OSError):
        return False
    return any(isinstance(e, dict) and _is_ours(e)
               for entries in hooks.values() if isinstance(entries, list) for e in entries)


def is_installed(adapter, scope, home, project_dir):
    try:
        path = adapter.settings_path(scope, home, project_dir)
        hooks = _load(path).get("hooks", {})
    except (ValueError, OSError):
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
            raise PermissionError("%s 에 쓸 권한이 없습니다. managed 범위는 관리자 권한(sudo)으로 실행하세요." % path)
        result["applied"] = True
    return result
