"""Detects secrets the user registered with `promptguard secret add` (keyed-hash match)."""
from promptguard.core.interfaces import Detector, Finding
from promptguard.secrets_store import SecretStore


class SecretDetector(Detector):
    name = "secrets"

    def __init__(self, config, ctx):
        super().__init__(config, ctx)
        self.store = SecretStore(ctx.home)

    def detect(self, text):
        return [Finding(type="SECRET", start=s, end=e, detector=self.name, label=label,
                        masked="[등록된 비밀값: %s]" % label, priority=0)
                for label, s, e in self.store.find(text)]
