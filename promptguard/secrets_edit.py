"""`promptguard secret edit`: manage registered secrets in a text editor (like `crontab -e`).

The editor opens a temporary file listing existing secrets as `label = ********`.
Adding `label = value` registers a value, deleting a line removes that secret.
On exit the values are hashed into the SecretStore and the temporary file is
deleted, so plaintext never stays on disk.

It requires an interactive terminal: an AI agent's shell has none, so the agent
cannot open it on the user's behalf and never sees the values.
"""
import os
import shlex
import shutil
import subprocess
import tempfile

from promptguard import osenv
from promptguard.secrets_store import MIN_LENGTH

MASK = "********"

HEADER = """\
# PromptGuard 비밀값 편집
#
# 한 줄에 하나씩:  이름 = 값
#   - 추가: 새 줄을 적는다.             예) 회사VPN = 여기에값
#   - 값 변경: ******** 를 새 값으로 바꾼다.
#   - 삭제: 그 줄을 지운다.
#   - 이름에는 '='를 쓸 수 없다. 값 앞뒤 공백은 무시된다. 값은 %d자 이상.
#   - '#'으로 시작하는 줄은 무시된다.
#
# 저장하고 편집기를 닫으면 값은 해시로만 저장되고 이 파일은 삭제된다.
# 아무것도 바꾸지 않으려면 저장하지 않고 닫는다.
""" % MIN_LENGTH


class EditError(Exception):
    pass


def render(entries):
    lines = [HEADER]
    for e in entries:
        lines.append("%s = %s" % (e["label"], MASK))
    return "\n".join(lines) + "\n"


def parse(text):
    """Return [(label, value)] in file order. Errors never quote the value."""
    rows, errors, seen = [], [], set()
    for no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            errors.append("%d번째 줄: '이름 = 값' 형식이 아닙니다." % no)
            continue
        label, value = (part.strip() for part in line.split("=", 1))
        if not label:
            errors.append("%d번째 줄: 이름이 비어 있습니다." % no)
        elif label in seen:
            errors.append("%d번째 줄: 이름 '%s'이(가) 중복됩니다." % (no, label))
        elif value != MASK and len(value) < MIN_LENGTH:
            errors.append("%d번째 줄 (%s): 값은 %d자 이상이어야 합니다." % (no, label, MIN_LENGTH))
        else:
            seen.add(label)
            rows.append((label, value))
    if errors:
        raise EditError("\n".join(errors))
    return rows


def plan(entries, rows):
    """Diff the edited rows against stored entries -> (add, keep, remove)."""
    existing = {e["label"] for e in entries}
    add, keep, errors = [], [], []
    for label, value in rows:
        if value == MASK:
            if label in existing:
                keep.append(label)
            else:
                errors.append("'%s': 새 항목에는 ******** 대신 실제 값을 적어야 합니다." % label)
        else:
            add.append((label, value))
    if errors:
        raise EditError("\n".join(errors))
    named = {label for label, _ in rows}
    remove = [e["label"] for e in entries if e["label"] not in named]
    return add, keep, remove


def editor_command(path, env=None):
    env = os.environ if env is None else env
    cmd = shlex.split(env.get("VISUAL") or env.get("EDITOR") or "vi")
    if os.path.basename(cmd[0]) in ("vi", "vim", "nvim"):
        # no swap file, no viminfo/shada: the values must not be copied elsewhere
        cmd += ["-n", "-i", "NONE"]
    return cmd + [path]


def _wipe(path):
    try:
        size = os.path.getsize(path)
        with open(path, "r+b") as f:
            f.write(b"\0" * size)
            f.flush()
            os.fsync(f.fileno())
    except OSError:
        pass


def edit(store, run=subprocess.call, ask=input, out=print):
    """Interactive loop. Returns a process exit code."""
    entries = store.entries()
    workdir = tempfile.mkdtemp(prefix="promptguard-secrets-")   # mode 0700
    if osenv.is_windows():
        osenv.restrict_windows_acl(workdir)    # best effort; the file itself is checked below
    path = os.path.join(workdir, "secrets.txt")
    try:
        original = render(entries)
        content = original
        while True:
            with os.fdopen(osenv.open_private(path), "w", encoding="utf-8") as f:
                f.write(content)
            if run(editor_command(path)) != 0:
                out("편집기가 오류로 끝났습니다. 아무것도 바꾸지 않았습니다.")
                return 1
            with open(path, encoding="utf-8") as f:
                content = f.read()
            if content == original:
                out("변경 없음.")
                return 0
            try:
                add, keep, remove = plan(entries, parse(content))
            except EditError as exc:
                out(str(exc))
                if ask("다시 편집할까요? [Y/n] ").strip().lower() in ("", "y", "yes"):
                    continue
                out("아무것도 바꾸지 않았습니다.")
                return 1
            break

        if remove:
            out("삭제할 항목: %s" % ", ".join(remove))
            if ask("삭제하면 되돌릴 수 없습니다. 계속할까요? [y/N] ").strip().lower() not in ("y", "yes"):
                out("아무것도 바꾸지 않았습니다.")
                return 1
        for label in remove:
            store.remove(label)
        for label, value in add:
            store.add(label, value)
        out("추가·변경 %d, 유지 %d, 삭제 %d (원문은 저장하지 않음)" % (len(add), len(keep), len(remove)))
        return 0
    finally:
        if os.path.exists(path):
            _wipe(path)
        shutil.rmtree(workdir, ignore_errors=True)
