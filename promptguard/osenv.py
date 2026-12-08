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
    grant = "%s:(OI)(CI)F" % user if os.path.isdir(path) else "%s:F" % user
    try:
        out = subprocess.run(["icacls", path, "/inheritance:r", "/grant:r", grant],
                             capture_output=True, text=True, errors="replace", timeout=20)
        return out.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def open_private(path, flags=os.O_WRONLY | os.O_CREAT | os.O_TRUNC):
    """Open `path` for writing so that only the current user can read it; returns an fd.

    POSIX: mode 0600. Windows ignores mode bits, so the file is first created empty, its ACL
    restricted to the current user (inheritance removed), and only then reopened for the
    content: secret material never sits in a file with inherited permissions. If the ACL
    cannot be set the empty file is removed and PermissionError is raised."""
    flags |= getattr(os, "O_BINARY", 0)
    if is_windows():
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), 0o600))
        if not restrict_windows_acl(path):
            os.remove(path)
            raise PermissionError("%s 를 현재 사용자 전용(ACL)으로 만들지 못했습니다. "
                                  "icacls 와 USERNAME 환경 변수를 확인하세요." % path)
        return os.open(path, flags, 0o600)
    fd = os.open(path, flags, 0o600)
    os.fchmod(fd, 0o600)
    return fd


# Accounts that may legitimately appear on a private directory's ACL on Windows.
_WINDOWS_ALLOWED = ("NT AUTHORITY\\SYSTEM", "BUILTIN\\Administrators")


def windows_acl_problem(path):
    """Return a problem string if principals other than the current user (and SYSTEM /
    Administrators) can access `path`, None if fine, or a note if it cannot be checked."""
    user = os.environ.get("USERNAME", "")
    try:
        out = subprocess.run(["icacls", path], capture_output=True, text=True, errors="replace", timeout=20)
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
