"""OS-specific bits kept in one place: Windows detection, private-directory ACLs, admin wording.

Everything checks ``sys.platform`` at call time (not import time) so tests can patch it.
"""
import os
import subprocess
import sys


def is_windows():
    return sys.platform == "win32"


def admin_hint():
    return "관리자 권한(관리자 PowerShell)" if is_windows() else "관리자 권한(sudo)"


def make_private_dir(path):
    """Create `path` readable only by the current user. POSIX: mode 0700. Windows: an ACL
    with inheritance removed and full control for the current user only (best effort —
    `doctor` reports it if the ACL could not be set)."""
    existed = os.path.isdir(path)
    os.makedirs(path, mode=0o700, exist_ok=True)
    if is_windows() and not existed:
        restrict_windows_acl(path)


def restrict_windows_acl(path):
    user = os.environ.get("USERNAME")
    if not user:
        return False
    try:
        out = subprocess.run(["icacls", path, "/inheritance:r", "/grant:r", "%s:(OI)(CI)F" % user],
                             capture_output=True, text=True, timeout=20)
        return out.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# Accounts that may legitimately appear on a private directory's ACL on Windows.
_WINDOWS_ALLOWED = ("NT AUTHORITY\\SYSTEM", "BUILTIN\\Administrators")


def windows_acl_problem(path):
    """Return a problem string if principals other than the current user (and SYSTEM /
    Administrators) can access `path`, None if fine, or a note if it cannot be checked."""
    user = os.environ.get("USERNAME", "")
    try:
        out = subprocess.run(["icacls", path], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:
        return "%s 권한을 확인하지 못했습니다 (icacls: %s)." % (path, exc)
    others = []
    for line in out.stdout.splitlines():
        line = line.replace(path, "", 1).strip()
        if ":" not in line or line.startswith("Successfully"):
            continue
        principal = line.split(":", 1)[0].strip()
        if principal in _WINDOWS_ALLOWED or principal.lower().endswith("\\" + user.lower()):
            continue
        others.append(principal)
    if others:
        return "%s 에 다른 계정의 접근 권한이 있습니다: %s" % (path, ", ".join(sorted(set(others))))
    return None
