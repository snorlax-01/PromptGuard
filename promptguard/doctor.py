"""Environment report for humans and for the AI installer (`promptguard doctor --json`)."""
import os
import sys

from promptguard import __version__, installer, osenv
from promptguard.core.runner import build
from promptguard.secrets_store import SecretStore

SCOPES = ("user", "project", "managed")


def report(home_dir, project_dir, promptguard_home=None):
    out = {"promptguard_version": __version__, "python": sys.version.split()[0], "repo": installer.REPO_ROOT,
           "problems": [], "clis": {}}
    if sys.version_info < (3, 9):
        out["problems"].append("Python 3.9 이상이 필요합니다.")
    try:
        ctx, registry, pipeline = build(promptguard_home)
    except Exception as exc:  # noqa: BLE001
        out["problems"].append("설정/플러그인 로딩 실패: %s: %s" % (type(exc).__name__, exc))
        return out
    out["promptguard_home"] = ctx.home
    out["config_sources"] = ctx.config.get("_sources", [])
    out["policy"] = {k: ctx.config.get("policy", {}).get(k) for k in ("prompt", "response", "file")}
    out["file_scan"] = ctx.config.get("file_scan", {})
    out["fail_mode"] = ctx.config.get("fail_mode")
    out["detectors"] = [d.name for d in pipeline.detectors]
    out["plugins"] = {kind: registry.names(kind) for kind in registry.KINDS}
    store = SecretStore(ctx.home)
    out["secrets"] = [{"label": e["label"], "length": e["length"]} for e in store.entries()]
    if osenv.is_windows():
        for path in (ctx.home, store.key_path, store.path):
            if os.path.exists(path):
                problem = osenv.windows_acl_problem(path)
                if problem:
                    out["problems"].append(problem + " (icacls로 현재 사용자만 접근하게 바꾸세요.)")
    elif os.path.exists(store.path) and os.stat(store.path).st_mode & 0o077:
        out["problems"].append("%s 권한이 너무 넓습니다 (chmod 600 필요)." % store.path)
    if osenv.is_windows():
        warning = installer.windows_python_warning(sys.executable)
        if warning:
            out["problems"].append(warning)

    for name in registry.names("adapter"):
        adapter = registry.get("adapter", name)()
        info = adapter.verify()
        installed = {}
        for scope in SCOPES:
            try:
                path = adapter.settings_path(scope, home_dir, project_dir)
            except ValueError:
                continue
            installed[scope] = {"path": path,
                                "installed": installer.is_installed(adapter, scope, home_dir, project_dir)}
            try:
                installer.has_any(adapter, scope, home_dir, project_dir)
            except installer.SettingsError as exc:
                out["problems"].append("%s(%s): %s" % (name, scope, exc))
        info["hooks"] = adapter.hook_events
        info["install_state"] = installed
        out["clis"][name] = info
        if info["installed"] and info.get("hooks_supported") is False:
            out["problems"].append("%s: 설치된 버전이 hook을 지원하지 않습니다." % name)
    return out


def format_text(rep):
    lines = ["PromptGuard %s  (python %s)" % (rep["promptguard_version"], rep["python"]),
             "repo: %s" % rep["repo"], "home: %s" % rep.get("promptguard_home", "-")]
    if "policy" in rep:
        lines.append("policy: prompt=%s response=%s fail_mode=%s"
                     % ((rep["policy"]["prompt"] or {}).get("on_detect"),
                        (rep["policy"]["response"] or {}).get("on_detect"), rep["fail_mode"]))
        lines.append("detectors: %s   secrets registered: %d" % (", ".join(rep["detectors"]), len(rep["secrets"])))
        fs = rep.get("file_scan") or {}
        lines.append("file_scan: %s" % ("off" if not fs.get("enabled") else "on (attachments=%s, read_tool=%s, file=%s)" % (
            fs.get("attachments", True), fs.get("read_tool", True), (rep["policy"].get("file") or {}).get("on_detect"))))
    for name, info in rep["clis"].items():
        mark = lambda v: {True: "yes", False: "NO", None: "?"}[v]  # noqa: E731
        scopes = ", ".join("%s=%s" % (s, "on" if v["installed"] else "-") for s, v in info["install_state"].items())
        lines.append("")
        lines.append("[%s] installed=%s version=%s hooks_supported=%s" % (
            name, mark(info["installed"]), info.get("version") or "-", mark(info.get("hooks_supported"))))
        lines.append("    hooks: %s   %s" % (", ".join(info["hooks"]), scopes))
        for note in info.get("notes", []):
            lines.append("    note: " + note)
    lines.append("")
    lines.append("problems: " + ("none" if not rep["problems"] else ""))
    lines.extend("  - " + p for p in rep["problems"])
    return "\n".join(lines)
