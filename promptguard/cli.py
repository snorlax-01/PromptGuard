import argparse
import getpass
import json
import os
import sys

from promptguard import __version__



PROMPT_HOOKS = ("UserPromptSubmit", "BeforeAgent")


def _use_utf8_streams():
    """CLIs exchange UTF-8 with hooks whatever the OS locale is (cp949 on Korean Windows)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _stdin_raw():
    """Raw bytes when stdin is a real stream; str when it was replaced (e.g. by tests)."""
    buffer = getattr(sys.stdin, "buffer", None)
    return buffer.read() if buffer is not None else sys.stdin.read()


def _read_stdin():
    raw = _stdin_raw()
    return raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw


def _read_text(arg):
    return _read_stdin() if arg in (None, "-") else arg


def cmd_hook(args):
    try:
        from promptguard.core.runner import run_hook
        reply = run_hook(args.cli, args.event, _stdin_raw(), home=args.home)
    except Exception as exc:  # noqa: BLE001 — last line of defence; run_hook already fails closed
        if args.event not in PROMPT_HOOKS:
            return 0
        if args.cli == "claude":  # hide Claude Code's "Original prompt: ..." echo (see adapters/claude.py)
            sys.stdout.write('{"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", '
                             '"suppressOriginalPrompt": true}}\n')
        sys.stderr.write("[PromptGuard] hook 실행 오류: %s: %s\n안전을 위해 프롬프트 전송을 차단했습니다.\n"
                         % (type(exc).__name__, exc))
        return 2
    if reply.stdout:
        sys.stdout.write(reply.stdout)
    if reply.stderr:
        sys.stderr.write(reply.stderr)
    return reply.exit_code


def cmd_detect(args):
    from promptguard.core.interfaces import PROMPT, Event
    from promptguard.core.runner import build
    ctx, _, pipeline = build(args.home)
    text = _read_text(args.text)
    findings = pipeline.inspect(text, PROMPT)
    decision = pipeline.policy.decide(Event(cli="cli", hook="detect", direction=PROMPT, text=text), findings)
    if args.json:
        print(json.dumps({"verdict": decision.verdict,
                          "findings": [{"type": f.type, "masked": f.masked, "start": f.start, "end": f.end,
                                        "detector": f.detector, "label": f.label} for f in findings]},
                         ensure_ascii=False, indent=2))
    else:
        print("verdict: %s" % decision.verdict)
        for f in findings:
            print("  %-6s %s  [%d:%d] (%s)" % (f.type, f.masked, f.start, f.end, f.detector))
    return 1 if findings else 0


SCOPES = ("user", "project", "managed")


def _targets(args, registry):
    return registry.names("adapter") if args.cli == "all" else (args.cli,)


def _registry(args):
    """Registry for install/uninstall/purge. A broken plugin must not prevent removal."""
    from promptguard.core.config import default_home, load_config
    from promptguard.core.registry import build_registry
    try:
        return build_registry(load_config(args.home or default_home()))
    except Exception as exc:  # noqa: BLE001
        print("경고: 설정/플러그인 로딩 실패 (%s: %s). 기본 어댑터만 사용합니다." % (type(exc).__name__, exc))
        return build_registry({})


def _install_like(args, uninstall=False):
    if args.scope == "all":
        if not uninstall:
            print("--scope all 은 uninstall 에서만 쓸 수 있습니다.")
            return 2
        status = 0
        for scope in SCOPES:
            args.scope = scope
            status |= _install_like(args, uninstall=True)
        args.scope = "all"
        return status
    from promptguard import installer
    registry = _registry(args)
    status = 0
    for name in _targets(args, registry):
        try:
            adapter = registry.get("adapter", name)()
            if uninstall:
                if not installer.has_any(adapter, args.scope, args.home_dir, args.project_dir):
                    continue
                res = installer.uninstall(adapter, args.scope, args.home_dir, args.project_dir, apply=args.apply)
            else:
                res = installer.install(adapter, args.scope, args.home_dir, args.project_dir,
                                        promptguard_home=args.home, apply=False)
                if args.apply and (res["verified"] or args.allow_unverified):
                    res = installer.install(adapter, args.scope, args.home_dir, args.project_dir,
                                            promptguard_home=args.home, apply=True)
        except ValueError as exc:
            if uninstall:   # scope not supported by this CLI: nothing could have been installed there
                continue
            print("[%s] 건너뜀: %s" % (name, exc))
            status = 1
            continue
        except (KeyError, PermissionError, installer.SettingsError) as exc:
            print("[%s] 건너뜀: %s" % (name, exc))
            status = 1
            continue
        print("[%s] %s" % (name, res["path"]))
        if not res["verified"]:
            print("  ! 미검증 스키마: docs/guide/installation.md Step 3으로 설치된 버전과 비교한 뒤 --allow-unverified 로 적용하세요.")
        for note in res["notes"]:
            print("  note: " + note)
        if not res["changed"]:
            print("  변경 없음 (이미 반영됨)")
        elif res["applied"]:
            print("  적용 완료" + (" (백업: %s)" % res["backup"] if res["backup"] else " (새 파일)"))
        else:
            print(res["diff"])
            print("  dry-run입니다. 적용하려면 --apply 를 추가하세요.")
    return status


def cmd_purge(args):
    from promptguard import removal
    from promptguard.core.config import default_home
    home = args.home or default_home()
    registry = _registry(args)
    left = removal.leftover_hooks(registry, args.home_dir, args.project_dir)
    if left:
        print("! 아직 설치된 hook이 있습니다: %s" % ", ".join("%s(%s)" % x for x in left))
        print("  먼저 제거하세요: bin/promptguard uninstall --cli all --scope all --apply")
        if not args.force:
            return 1
    files = removal.state_files(home)
    if args.backups:
        files += removal.backup_files(registry, args.home_dir, args.project_dir)
    if not files:
        print("삭제할 PromptGuard 파일이 없습니다 (%s)." % home)
    else:
        print("삭제 대상:")
        for path in files:
            print("  " + path)
        if not args.backups:
            print("(설정 백업 *.bak-promptguard-* 는 유지합니다. 함께 지우려면 --backups)")
    managed = removal.managed_config()
    if managed:
        print("조직 정책 파일은 관리자 권한으로 직접 지우세요: %s" % removal.remove_hint(managed))
    if files and not args.apply:
        print("dry-run입니다. 삭제하려면 --apply 를 추가하세요. 등록한 비밀값과 감사 로그는 복구할 수 없습니다.")
        return 0
    if files:
        removal.purge(home, files)
        print("삭제 완료: %d개 파일" % len(files))
    return 0


def cmd_doctor(args):
    from promptguard import doctor
    rep = doctor.report(args.home_dir, args.project_dir, args.home)
    print(json.dumps(rep, ensure_ascii=False, indent=2) if args.json else doctor.format_text(rep))
    return 1 if rep["problems"] else 0


def cmd_secret(args):
    from promptguard.core.config import default_home
    from promptguard.secrets_store import SecretStore
    store = SecretStore(args.home or default_home())
    if args.action == "edit":
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("secret edit은 대화형 터미널에서만 실행됩니다. "
                  "AI 에이전트에게 맡기지 말고 별도 터미널 창에서 직접 실행하세요.")
            return 2
        from promptguard.secrets_edit import edit
        return edit(store)
    if args.action == "add":
        if not args.label:
            print("--label 이 필요합니다.")
            return 2
        if args.stdin:
            value = (_read_stdin().splitlines() or [""])[0]
        else:
            value = getpass.getpass("등록할 비밀값 (화면에 표시되지 않음): ")
            if value != getpass.getpass("한 번 더 입력: "):
                print("두 입력이 다릅니다.")
                return 2
        try:
            store.add(args.label, value)
        except ValueError as exc:
            print(exc)
            return 2
        print("등록됨: %s (%d자, 원문은 저장하지 않음)" % (args.label, len(value)))
    elif args.action == "list":
        for e in store.entries():
            print("%-20s %3d자  %s" % (e["label"], e["length"], e["created"]))
    elif args.action == "remove":
        print("삭제됨: %d건" % store.remove(args.label))
    return 0


def cmd_audit(args):
    from promptguard.core.config import default_home
    path = os.path.join(args.home or default_home(), "audit.jsonl")
    if not os.path.exists(path):
        print("감사 로그가 없습니다: " + path)
        return 0
    with open(path, encoding="utf-8") as f:
        for line in f.readlines()[-args.n:]:
            sys.stdout.write(line)
    return 0


def cmd_config(args):
    from promptguard.core.runner import build
    ctx, _, _ = build(args.home)
    print(json.dumps(ctx.config, ensure_ascii=False, indent=2))
    return 0


def cmd_selftest(args):
    import unittest
    from promptguard.core.config import REPO_ROOT, default_home
    # Contract tests load plugins from this home's config (see tests/contract/test_contracts.py).
    os.environ["PROMPTGUARD_SELFTEST_HOME"] = args.home or default_home()
    suite = unittest.defaultTestLoader.discover(os.path.join(REPO_ROOT, "tests"), top_level_dir=REPO_ROOT)
    result = unittest.TextTestRunner(verbosity=1 if not args.verbose else 2).run(suite)
    return 0 if result.wasSuccessful() else 1


def build_parser():
    p = argparse.ArgumentParser(prog="promptguard", description="LLM CLI 개인정보 유출 방지 프레임워크")
    p.add_argument("--version", action="version", version="promptguard " + __version__)
    p.add_argument("--home", help="PromptGuard 상태 디렉터리 (기본: $PROMPTGUARD_HOME 또는 ~/.promptguard)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("hook", help="CLI hook에서 호출됨 (stdin: hook JSON)")
    s.add_argument("cli")
    s.add_argument("event")
    s.set_defaults(func=cmd_hook)

    s = sub.add_parser("detect", help="텍스트 검사 (stdin 또는 인자)")
    s.add_argument("text", nargs="?")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_detect)

    for name, func, helptext in (("install", lambda a: _install_like(a), "CLI에 prehook/posthook 등록"),
                                 ("uninstall", lambda a: _install_like(a, uninstall=True), "등록한 hook 제거")):
        s = sub.add_parser(name, help=helptext)
        s.add_argument("--cli", required=True, help="claude | gemini | codex | 플러그인 어댑터 이름 | all")
        s.add_argument("--scope", required=True, choices=SCOPES + (("all",) if name == "uninstall" else ()))
        s.add_argument("--project-dir", default=os.getcwd())
        s.add_argument("--home-dir", default=os.path.expanduser("~"), help=argparse.SUPPRESS)
        s.add_argument("--apply", action="store_true", help="실제로 파일을 수정 (기본은 dry-run)")
        s.add_argument("--allow-unverified", action="store_true",
                       help="스키마가 검증되지 않은 어댑터(codex)도 적용")
        s.set_defaults(func=func)

    s = sub.add_parser("doctor", help="환경 진단")
    s.add_argument("--json", action="store_true")
    s.add_argument("--project-dir", default=os.getcwd())
    s.add_argument("--home-dir", default=os.path.expanduser("~"), help=argparse.SUPPRESS)
    s.set_defaults(func=cmd_doctor)

    s = sub.add_parser("secret", help="개인 비밀값 등록/조회/삭제 (해시로만 저장)")
    s.add_argument("action", choices=("edit", "add", "list", "remove"),
                   help="edit: 편집기로 한 번에 관리 (별도 터미널에서 직접 실행)")
    s.add_argument("--label")
    s.add_argument("--stdin", action="store_true", help="값을 stdin 첫 줄에서 읽음 (자동화용)")
    s.set_defaults(func=cmd_secret)

    s = sub.add_parser("purge", help="로컬 상태 삭제 (비밀값·키·감사 로그·개인 설정). hook 제거 후 실행")
    s.add_argument("--backups", action="store_true", help="설정 파일 백업(*.bak-promptguard-*)도 삭제")
    s.add_argument("--force", action="store_true", help="hook이 남아 있어도 진행")
    s.add_argument("--apply", action="store_true", help="실제로 삭제 (기본은 dry-run)")
    s.add_argument("--project-dir", default=os.getcwd())
    s.add_argument("--home-dir", default=os.path.expanduser("~"), help=argparse.SUPPRESS)
    s.set_defaults(func=cmd_purge)

    s = sub.add_parser("audit", help="감사 로그 마지막 N건")
    s.add_argument("-n", type=int, default=20)
    s.set_defaults(func=cmd_audit)

    s = sub.add_parser("config", help="적용 중인 설정 출력")
    s.set_defaults(func=cmd_config)

    s = sub.add_parser("selftest", help="테스트 실행")
    s.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(func=cmd_selftest)
    return p


def main(argv=None):
    _use_utf8_streams()
    args = build_parser().parse_args(argv)
    if args.home:
        args.home = os.path.abspath(os.path.expanduser(args.home))
    return args.func(args)
