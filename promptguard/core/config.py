"""Layered configuration: built-in default < user (~/.promptguard/config.json) < managed.

There is deliberately no per-project layer: a repository must not be able to switch
the guard off for whoever opens it. The managed layer is loaded last so an
organisation can enforce policy.
"""
import copy
import json
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_CONFIG = os.path.join(REPO_ROOT, "config", "default.json")


def default_home():
    return os.environ.get("PROMPTGUARD_HOME") or os.path.join(os.path.expanduser("~"), ".promptguard")


def managed_config_path():
    if os.environ.get("PROMPTGUARD_MANAGED_CONFIG"):
        return os.environ["PROMPTGUARD_MANAGED_CONFIG"]
    if sys.platform == "win32":
        return None     # managed scope is not supported on Windows
    if sys.platform == "darwin":
        return "/Library/Application Support/PromptGuard/config.json"
    return "/etc/promptguard/config.json"


def deep_merge(base, override):
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_config(home=None):
    home = home or default_home()
    layers = [("default", DEFAULT_CONFIG),
              ("user", os.path.join(home, "config.json")),
              ("managed", managed_config_path())]
    if not os.path.isfile(DEFAULT_CONFIG):
        # The built-in layer defines every detector and action. Without it the pipeline would
        # inspect nothing and allow everything, so its absence is an error, not an empty layer.
        raise FileNotFoundError("기본 설정 파일이 없습니다: %s (저장소가 손상됐습니다. 다시 받으세요.)" % DEFAULT_CONFIG)
    config, sources = {}, []
    for name, path in layers:
        if path and os.path.isfile(path):
            config = deep_merge(config, _read(path))
            sources.append({"layer": name, "path": path})
    config["_sources"] = sources
    return config
