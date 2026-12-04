from promptguard.core.config import load_config
from promptguard.core.interfaces import Context
from promptguard.core.pipeline import Pipeline
from promptguard.core.registry import build_registry


def pipeline_for(home):
    config = load_config(home)
    ctx = Context(config=config, home=home)
    return Pipeline.from_config(ctx, build_registry(config))
