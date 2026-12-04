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
    env = {"PATH": "/usr/bin:/bin", "HOME": home,
           "PROMPTGUARD_MANAGED_CONFIG": os.environ.get("PROMPTGUARD_MANAGED_CONFIG", "")}
    proc = subprocess.run([sys.executable, ENTRY, "--home", home, "hook", cli, event],
                          input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=30)
    return proc
