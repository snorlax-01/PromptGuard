"""Hook entry point: native CLI payload in, native CLI reply out.

Fail-closed: if anything goes wrong while inspecting a *prompt*, the prompt is
blocked (config "fail_mode": "closed"). A crashing hook would otherwise be treated
by the CLI as a non-blocking error and the prompt would go out unchecked.
"""
import json

from promptguard.core.config import default_home, load_config
from promptguard.core.interfaces import PROMPT, Context, Event, HookReply, Outcome
from promptguard.core.pipeline import Pipeline
from promptguard.core.registry import build_registry


def build(home=None, config=None):
    home = home or default_home()
    config = config if config is not None else load_config(home)
    ctx = Context(config=config, home=home)
    registry = build_registry(config)
    return ctx, registry, Pipeline.from_config(ctx, registry)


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
        ctx, registry, pipeline = build(home, config)
        adapter = registry.get("adapter", cli)()
        payload = json.loads(stdin_text) if stdin_text.strip() else {}
        event = adapter.parse(hook, payload, ctx)
        if event is None or not event.text:
            return HookReply(0)
        return adapter.render(event, pipeline.run(event))
    except Exception as exc:  # noqa: BLE001 — any failure must map to a safe reply
        direction = adapter.hook_events.get(hook) if adapter is not None else None
        is_prompt = (direction or _direction(cli, hook)) == PROMPT
        message = "[PromptGuard] 검사 중 오류가 발생했습니다: %s: %s" % (type(exc).__name__, exc)
        if is_prompt and fail_mode == "closed":
            message += "\n안전을 위해 이번 프롬프트 전송을 차단했습니다 (fail-closed). `promptguard doctor`로 점검하세요."
            outcome = Outcome(block=True, user_message=message)
        else:
            outcome = Outcome(user_message=message)
        if adapter is None:
            stdout = ""
            if outcome.block and cli == "claude":
                from promptguard.adapters.claude import SUPPRESS_ORIGINAL_PROMPT
                stdout = SUPPRESS_ORIGINAL_PROMPT
            return HookReply(2 if outcome.block else 0, stdout=stdout, stderr=message + "\n")
        return adapter.render(Event(cli=cli, hook=hook, direction=PROMPT if is_prompt else "response", text=""),
                              outcome)


def _direction(cli, hook):
    # Known without loading config, so it works even when config/plugins are broken.
    prompt_hooks = {"UserPromptSubmit", "BeforeAgent"}
    return PROMPT if hook in prompt_hooks else "response"
