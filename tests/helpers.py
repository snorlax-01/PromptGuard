import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRY = os.path.join(REPO, "bin", "promptguard")


class TempHome:
    """Isolated PROMPTGUARD_HOME (+ optional user config) for one test."""

    def __init__(self, config=None):
        self.path = tempfile.mkdtemp(prefix="promptguard-test-")
        if config is not None:
            with open(os.path.join(self.path, "config.json"), "w", encoding="utf-8") as f:
                json.dump(config, f)

    def cleanup(self):
        shutil.rmtree(self.path, ignore_errors=True)


def run_hook(home, cli, event, payload):
    """Run the hook exactly as a CLI would: new process, JSON on stdin, empty-ish env."""
    return run_hook_raw(home, cli, event, json.dumps(payload, ensure_ascii=False).encode("utf-8"))


def hook_env(home, **extra):
    """Minimal environment like a CLI's hook process. Windows needs a few system variables
    for Python to start at all."""
    env = {"PATH": os.defpath if os.name != "nt" else os.environ.get("PATH", ""), "HOME": home,
           "PROMPTGUARD_MANAGED_CONFIG": os.environ.get("PROMPTGUARD_MANAGED_CONFIG", "")}
    for name in ("SYSTEMROOT", "USERPROFILE", "PATHEXT", "TEMP", "TMP", "USERNAME"):
        if name in os.environ:
            env[name] = os.environ[name]
    env.update(extra)
    return env


def run_hook_raw(home, cli, event, stdin_bytes, **env_extra):
    """Run the hook with exact stdin bytes (CLIs send UTF-8); returns text decoded as UTF-8."""
    proc = subprocess.run([sys.executable, ENTRY, "--home", home, "hook", cli, event],
                          input=stdin_bytes, capture_output=True, env=hook_env(home, **env_extra), timeout=30)
    proc.stdout = proc.stdout.decode("utf-8", "replace")
    proc.stderr = proc.stderr.decode("utf-8", "replace")
    return proc
