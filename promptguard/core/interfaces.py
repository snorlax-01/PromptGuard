"""Framework contracts.

Every hook event from every CLI goes through the same pipeline:

    CliAdapter.parse -> Detector* -> Policy -> Action* -> AuditSink* -> CliAdapter.render

Features are added by implementing one of the classes below and registering it
(see core/registry.py and docs/EXTENDING.md). The core never needs to change.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

PROMPT = "prompt"      # text about to leave the machine (prehook)
RESPONSE = "response"  # text that came back from the model (posthook)
FILE = "file"          # file content about to reach the model (@attachment, Read tool)
OUTBOUND = (PROMPT, FILE)

ALLOW = "allow"
WARN = "warn"
BLOCK = "block"


@dataclass
class Finding:
    type: str             # EMAIL, PHONE, RRN, CARD, SECRET, ...
    start: int
    end: int
    detector: str
    masked: str           # display-safe rendering; must never contain the raw value
    label: str = ""       # human label (e.g. the name a secret was registered under)
    priority: int = 100   # lower wins when spans overlap


@dataclass
class Event:
    cli: str
    hook: str             # native hook name, e.g. UserPromptSubmit
    direction: str        # PROMPT, RESPONSE or FILE
    text: str
    session_id: str = ""
    cwd: str = ""
    acknowledged: bool = False   # user explicitly approved (ack marker)
    payload: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Decision:
    verdict: str                          # ALLOW / WARN / BLOCK
    findings: List[Finding] = field(default_factory=list)
    ack_allowed: bool = False             # user may resend with the ack marker
    reason: str = ""


@dataclass
class Outcome:
    block: bool = False
    user_message: str = ""      # shown to the user only, never sent to the model
    model_context: str = ""     # text the model may see (Claude: additionalContext / deny reason). Masked/typed only, never user data.


@dataclass
class HookReply:
    exit_code: int = 0
    stdout: str = ""
    stderr: str = ""


@dataclass
class InstallSpec:
    path: str                                   # settings file to patch
    hooks: Dict[str, List[Dict[str, Any]]]      # event name -> hook entries to add
    notes: List[str] = field(default_factory=list)
    verified: bool = True                       # False: schema not confirmed for this CLI version


class Detector:
    name = "detector"

    def __init__(self, config: Dict[str, Any], ctx: "Context"):
        self.config = config
        self.ctx = ctx

    def detect(self, text: str) -> List[Finding]:
        raise NotImplementedError


class Policy:
    name = "policy"

    def __init__(self, config: Dict[str, Any], ctx: "Context"):
        self.config = config
        self.ctx = ctx

    def decide(self, event: Event, findings: List[Finding]) -> Decision:
        raise NotImplementedError


class Action:
    name = "action"
    verdicts = ()   # verdicts this action reacts to

    def __init__(self, config: Dict[str, Any], ctx: "Context"):
        self.config = config
        self.ctx = ctx

    def apply(self, event: Event, decision: Decision, outcome: Outcome) -> Outcome:
        raise NotImplementedError


class AuditSink:
    name = "sink"

    def __init__(self, config: Dict[str, Any], ctx: "Context"):
        self.config = config
        self.ctx = ctx

    def record(self, event: Event, decision: Decision) -> None:
        raise NotImplementedError


class CliAdapter:
    """Everything CLI-specific lives here: hook I/O format and where hooks are installed."""
    name = "cli"
    executable = ""
    hook_events: Dict[str, str] = {}   # native event name -> PROMPT / RESPONSE / FILE

    def parse(self, hook: str, payload: Dict[str, Any], ctx: "Context") -> Optional[Event]:
        raise NotImplementedError

    def render(self, event: Event, outcome: Outcome) -> HookReply:
        raise NotImplementedError

    def attachments(self, event: Event, ctx: "Context") -> List[str]:
        """Paths of files the user attached to a prompt (e.g. `@file`). Default: none."""
        return []

    def settings_path(self, scope: str, home: str, project_dir: str) -> str:
        raise NotImplementedError

    def install_spec(self, scope: str, command_for, home: str, project_dir: str) -> InstallSpec:
        """command_for(event_name) returns the shell command the CLI should run for that hook."""
        raise NotImplementedError

    def verify(self) -> Dict[str, Any]:
        """Report what the installed CLI supports (installed, version, hooks_supported, notes)."""
        raise NotImplementedError


@dataclass
class Context:
    config: Dict[str, Any]
    home: str    # PROMPTGUARD_HOME: local state (secrets, audit log)
