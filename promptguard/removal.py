"""Removing PromptGuard's local state (`promptguard purge`).

Hook removal is installer.uninstall. This module deletes what PromptGuard itself created
under PROMPTGUARD_HOME and, on request, the settings backups the installer left behind.
Only known file names are deleted; the directory is removed only if it is then empty.
"""
import glob
import os

from promptguard.core.config import managed_config_path

STATE_FILES = ("config.json", "secret.key", "secrets.json", "audit.jsonl")
BACKUP_GLOB = "*.bak-promptguard-*"


def state_files(home):
    names = list(STATE_FILES) + [n for n in _listdir(home) if n.endswith(".tmp")]
    return [os.path.join(home, n) for n in names if os.path.isfile(os.path.join(home, n))]


def backup_files(registry, home_dir, project_dir):
    found = set()
    for name in registry.names("adapter"):
        adapter = registry.get("adapter", name)()
        for scope in ("user", "project", "managed"):
            try:
                settings = adapter.settings_path(scope, home_dir, project_dir)
            except ValueError:
                continue
            found.update(glob.glob(os.path.join(os.path.dirname(settings), BACKUP_GLOB)))
    return sorted(found)


def leftover_hooks(registry, home_dir, project_dir):
    from promptguard import installer
    left = []
    for name in registry.names("adapter"):
        adapter = registry.get("adapter", name)()
        for scope in ("user", "project", "managed"):
            try:
                if installer.has_any(adapter, scope, home_dir, project_dir):
                    left.append((name, scope))
            except installer.SettingsError:
                # Cannot tell whether our hook is still there: treat it as present so purge stops.
                left.append((name, scope + ", 설정 파일 읽기 실패"))
    return left


def purge(home, files):
    removed = []
    for path in files:
        os.remove(path)
        removed.append(path)
    if os.path.isdir(home) and not _listdir(home):
        os.rmdir(home)
    return removed


def managed_config():
    path = managed_config_path()
    return path if path and os.path.exists(path) else None


def remove_hint(path):
    from promptguard import osenv
    if osenv.is_windows():
        return "관리자 PowerShell에서 Remove-Item -LiteralPath '%s'" % path
    return "sudo rm '%s'" % path


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []
