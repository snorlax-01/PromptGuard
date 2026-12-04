"""Registry of personal secrets (passwords, API keys, ...) stored as keyed hashes only.

Layout under PROMPTGUARD_HOME:
  secret.key    32 random bytes, mode 0600 — HMAC key, never leaves the machine
  secrets.json  [{"label", "length", "hmac", "created"}], mode 0600 — no plaintext

Limitation: anyone holding both files can test guesses offline (dictionary attack).
The key and hashes protect against casual disclosure, not a compromised account.
"""
import datetime
import hashlib
import hmac
import json
import os

MIN_LENGTH = 6


def _write_private(path, data: bytes):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


class SecretStore:
    def __init__(self, home):
        self.home = home
        self.key_path = os.path.join(home, "secret.key")
        self.path = os.path.join(home, "secrets.json")

    def _key(self, create=False):
        if not os.path.exists(self.key_path):
            if not create:
                return None
            os.makedirs(self.home, mode=0o700, exist_ok=True)
            _write_private(self.key_path, os.urandom(32))
        with open(self.key_path, "rb") as f:
            return f.read()

    def _digest(self, key, value):
        return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()

    def entries(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def _save(self, entries):
        os.makedirs(self.home, mode=0o700, exist_ok=True)
        _write_private(self.path, json.dumps(entries, ensure_ascii=False, indent=2).encode("utf-8"))

    def add(self, label, value):
        if len(value) < MIN_LENGTH:
            raise ValueError("비밀값은 최소 %d자 이상이어야 합니다 (짧은 값은 오탐이 많습니다)." % MIN_LENGTH)
        key = self._key(create=True)
        entries = [e for e in self.entries() if e["label"] != label]
        entries.append({"label": label, "length": len(value), "hmac": self._digest(key, value),
                        "created": datetime.datetime.now().isoformat(timespec="seconds")})
        self._save(entries)

    def remove(self, label):
        entries = self.entries()
        kept = [e for e in entries if e["label"] != label]
        self._save(kept)
        return len(entries) - len(kept)

    def find(self, text):
        """Yield (label, start, end) for every registered secret occurring in text."""
        entries = self.entries()
        key = self._key()
        if not entries or key is None:
            return
        by_length = {}
        for e in entries:
            by_length.setdefault(e["length"], {})[e["hmac"]] = e["label"]
        for length, digests in by_length.items():
            for i in range(len(text) - length + 1):
                label = digests.get(self._digest(key, text[i:i + length]))
                if label is not None:
                    yield label, i, i + length
