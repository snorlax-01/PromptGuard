"""Plugin registry.

Built-ins register themselves here. External plugins are modules listed in
config["plugins"] that expose `register(registry)`; config["plugin_paths"] is
prepended to sys.path so they can live outside this repository.
"""
import importlib
import sys


class Registry:
    KINDS = ("detector", "policy", "action", "sink", "adapter")

    def __init__(self):
        self._items = {kind: {} for kind in self.KINDS}

    def add(self, kind, name, cls):
        if kind not in self._items:
            raise ValueError("unknown plugin kind: %s" % kind)
        self._items[kind][name] = cls

    def get(self, kind, name):
        try:
            return self._items[kind][name]
        except KeyError:
            raise KeyError("%s '%s' is not registered (available: %s)"
                           % (kind, name, ", ".join(sorted(self._items[kind])) or "none"))

    def names(self, kind):
        return sorted(self._items[kind])


def build_registry(config):
    from promptguard.actions import block, warn
    from promptguard.adapters import claude, codex, gemini
    from promptguard.detectors import regex_pii, secrets
    from promptguard.policy import rules
    from promptguard.sinks import jsonl

    reg = Registry()
    reg.add("detector", "regex_pii", regex_pii.RegexPIIDetector)
    reg.add("detector", "secrets", secrets.SecretDetector)
    reg.add("policy", "rules", rules.RulesPolicy)
    reg.add("action", "block", block.BlockAction)
    reg.add("action", "warn", warn.WarnAction)
    reg.add("sink", "jsonl", jsonl.JsonlSink)
    reg.add("adapter", "claude", claude.ClaudeAdapter)
    reg.add("adapter", "gemini", gemini.GeminiAdapter)
    reg.add("adapter", "codex", codex.CodexAdapter)

    for path in config.get("plugin_paths", []):
        if path not in sys.path:
            sys.path.insert(0, path)
    for module_name in config.get("plugins", []):
        importlib.import_module(module_name).register(reg)
    return reg
