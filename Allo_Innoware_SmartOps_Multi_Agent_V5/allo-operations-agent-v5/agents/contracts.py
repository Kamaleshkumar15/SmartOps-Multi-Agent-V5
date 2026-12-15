"""Small typed contracts for the Python agent supervisor and its telemetry."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable
from config import Settings
from models import Task
from sheets import Snapshot

@dataclass(frozen=True)
class AgentSpec:
    name: str
    mode: str
    capability: str

SPECS = (
    AgentSpec("integrity", "RULES", "Validate tasks, ledger, routing and completion records"),
    AgentSpec("recurrence", "RULES", "Create exactly one active cycle when required"),
    AgentSpec("acknowledgement", "RULES", "Record manager review after an alert"),
    AgentSpec("completion", "RULES", "Validate input and stamp immutable proof and time"),
    AgentSpec("pending_monitor", "RULES", "Update task state and overdue age"),
    AgentSpec("delivery_review", "RULES", "Apply one-time approved reconciliation commands"),
    AgentSpec("sla_planner", "RULES", "Select the highest eligible stage and group recipients"),
    AgentSpec("communication", "GEMINI_OR_TEMPLATE", "Draft email wording only; verified details appended by the renderer"),
    AgentSpec("delivery", "RULES", "Reserve and dispatch eligible digests using the outbox"),
    AgentSpec("reporting", "RULES", "Summarize status, delivery, and acknowledgement metrics"),
)

@dataclass
class WorkflowState:
    snapshot: Snapshot
    cfg: Settings
    now: datetime
    repo: Any
    guard: Callable[[], None]
    mailer: Any
    writer: Callable[..., dict]
    dry_run: bool
    deadline: float
    tasks: dict[str, Task] = field(default_factory=dict)
    # Only policy produces these groups; they are revalidated by delivery.
    plans: list = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=lambda: {
        "Cycles_Created": 0, "Completions_Processed": 0, "Emails_Sent": 0,
        "Delivery_Attempts": 0, "Deferred_Digests": 0, "Reviews_Applied": 0,
        "Review_Required": 0, "AI_Generated": 0, "Template_Generated": 0,
    })
    trace: list[dict] = field(default_factory=list)
    operational_summary: dict = field(default_factory=dict)

    def commit(self):
        if self.dry_run:
            raise RuntimeError("Dry-run agents cannot commit operational state")
        self.guard()
        self.repo.commit(self.snapshot)
