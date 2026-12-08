"""Hook entry point: native CLI payload in, native CLI reply out.

Fail-closed: if anything goes wrong while inspecting a *prompt*, the prompt is
blocked (config "fail_mode": "closed"). A crashing hook would otherwise be treated
by the CLI as a non-blocking error and the prompt would go out unchecked.
"""
import json

from promptguard.core.config import default_home, load_config
from promptguard.core import files
from promptguard.core.interfaces import FILE, OUTBOUND, PROMPT, RESPONSE, Context, Event, HookReply, Outcome
from promptguard.core.pipeline import Pipeline
from promptguard.core.registry import build_registry


def build(home=None, config=None):
    ctx, registry = _context(home, config)
    return ctx, registry, Pipeline.from_config(ctx, registry)


def _context(home=None, config=None):
    home = home or default_home()
    config = config if config is not None else load_config(home)
    return Context(config=config, home=home), build_registry(config)


def run_hook(cli, hook, stdin_text, home=None) -> HookReply:
    """stdin_text may be bytes (raw hook stdin). It is decoded here, inside the fail-closed
    guard, because CLIs send UTF-8 regardless of the OS locale (e.g. cp949 on Korean Windows)."""
    adapter = None
    fail_mode = "closed"
    try:
        if isinstance(stdin_text, bytes):
            stdin_text = stdin_text.decode("utf-8-sig")
        config = load_config(home or default_home())
        fail_mode = config.get("fail_mode", "closed")
        ctx, registry = _context(home, config)
        # Resolve the adapter before building the pipeline, so a pipeline failure is still
        # mapped through the adapter's own event directions (custom prompt hooks fail closed).
        adapter = registry.get("adapter", cli)()
        pipeline = Pipeline.from_config(ctx, registry)
        payload = json.loads(stdin_text) if stdin_text.strip() else {}
        event = adapter.parse(hook, payload, ctx)
        if event is None:
            return HookReply(0)
        outcomes = [pipeline.run(event)] if event.text else []
        if event.direction == PROMPT:
            outcomes += [pipeline.run(f) for f in attachment_events(adapter, event, ctx)]
        if not outcomes:
            return HookReply(0)
        return adapter.render(event, merge(outcomes))
    except Exception as exc:  # noqa: BLE001 — any failure must map to a safe reply
        direction = (adapter.hook_events.get(hook) if adapter is not None else None) or _direction(cli, hook)
        message = "[PromptGuard] 검사 중 오류가 발생했습니다: %s: %s" % (type(exc).__name__, exc)
        if direction in OUTBOUND and fail_mode == "closed":
            message += "\n안전을 위해 이번 프롬프트 전송을 차단했습니다 (fail-closed). `promptguard doctor`로 점검하세요."
            outcome = Outcome(block=True, user_message=message, model_context=message)
        else:
            outcome = Outcome(user_message=message)
        if adapter is None:
            stdout = ""
            if outcome.block and cli == "claude" and direction == PROMPT:
                from promptguard.adapters.claude import SUPPRESS_ORIGINAL_PROMPT
                stdout = SUPPRESS_ORIGINAL_PROMPT
            return HookReply(2 if outcome.block else 0, stdout=stdout, stderr=message + "\n")
        return adapter.render(Event(cli=cli, hook=hook, direction=direction, text=""), outcome)


def attachment_events(adapter, event, ctx):
    for path in adapter.attachments(event, ctx):
        fev = files.file_event(event.cli, event.hook, path, ctx, source="attachment",
                               session_id=event.session_id, cwd=event.cwd, acknowledged=event.acknowledged)
        if fev is not None and fev.text:
            yield fev


def merge(outcomes):
    """One reply for a prompt plus its attachments: blocked if any part is blocked."""
    if len(outcomes) == 1:
        return outcomes[0]
    blocked = [o for o in outcomes if o.block]
    shown = blocked or outcomes
    return Outcome(block=bool(blocked),
                   user_message="\n\n".join(o.user_message for o in shown if o.user_message),
                   model_context="\n".join(o.model_context for o in shown if o.model_context))


_KNOWN_RESPONSE_HOOKS = {"Stop", "AfterAgent"}


def _direction(cli, hook):
    # Known without loading config, so it works even when config/plugins are broken.
    if hook in {"UserPromptSubmit", "BeforeAgent"}:
        return PROMPT
    if hook == "PreToolUse":
        return FILE
    if hook in _KNOWN_RESPONSE_HOOKS:
        return RESPONSE
    # Unknown event of an adapter we could not load: it may be a prompt hook, so fail closed.
    return PROMPT
