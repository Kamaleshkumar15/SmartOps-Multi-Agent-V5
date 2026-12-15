"""Deterministic agent execution, trace collection and fail-closed stage ordering."""
from time import monotonic
from agents.contracts import WorkflowState
from agents.specialists import (IntegrityAgent, RecurrenceAgent, AcknowledgementAgent, CompletionAgent,
    PendingMonitorAgent, DeliveryReviewAgent, SLAPlannerAgent, DeliveryAgent, ReportingAgent)

class Supervisor:
    """Dispatch fixed specialists; neither AI nor user input can change the graph."""
    def __init__(self, state: WorkflowState):
        self.state = state

    def step(self, name, worker, *, phase=""):
        trace = {"agent": name, "phase": phase, "mode": "RULES", "state": "RUNNING", "metrics": {}}
        self.state.trace.append(trace)
        started = monotonic()
        try:
            trace["metrics"] = worker.run(self.state)
            trace["state"] = "OK"
            if name == "delivery" and (trace["metrics"]["errors"] or trace["metrics"]["deferred"]):
                trace["state"] = "ATTENTION"
            return trace["metrics"]
        except Exception as error:
            trace.update(state="FAILED", error_type=type(error).__name__)
            raise
        finally:
            trace["duration_ms"] = round((monotonic() - started)*1000, 3)

    def skip(self, name, reason, mode="RULES"):
        self.state.trace.append({"agent": name, "phase": "", "mode": mode, "state": "SKIPPED",
                                 "metrics": {}, "reason": reason, "duration_ms": 0})

    def execute(self, preview=False):
        s = self.state
        self.step("integrity", IntegrityAgent())
        self.step("recurrence", RecurrenceAgent(), phase="before_proof")
        self.step("acknowledgement", AcknowledgementAgent())
        self.step("completion", CompletionAgent())
        self.step("recurrence", RecurrenceAgent(), phase="after_proof")
        self.step("pending_monitor", PendingMonitorAgent())
        s.events += [f"State change {s.snapshot.rows(n)[i-1].get('Cycle_ID','')}: {k}"
                     for n,i,k,v in s.snapshot.changes() if n=="Task_Tracker"]
        if s.dry_run:
            self.skip("delivery_review", "DRY_RUN_NO_REVIEW_MUTATION")
            self.step("sla_planner", SLAPlannerAgent())
            self.skip("communication", "DRY_RUN_NO_GEMINI", "GEMINI_OR_TEMPLATE")
            self.skip("delivery", "DRY_RUN_NO_SEND")
            self.step("reporting", ReportingAgent())
            result = self.result()
            result.update(dry_run=True, plans=[{"kind":k,"recipient":r,"cycles":[x["Cycle_ID"] for x in rows]}
                                                    for k,r,_,_,rows in s.plans])
            if preview:
                from preview import build
                result["email_previews"] = build(s.snapshot,s.repo,s.tasks,s.cfg,s.now)
            return result
        self.step("delivery_review", DeliveryReviewAgent())
        self.step("sla_planner", SLAPlannerAgent())
        # Commit all deterministic transitions before any SMTP attempt.
        s.commit()
        if s.cfg.email_enabled and s.cfg.working(s.now.date()):
            delivery = self.step("delivery", DeliveryAgent())
            # Wording occurs within the durable delivery flow, not independently.
            worded = delivery["ai_worded"] + delivery["template_worded"]
            s.trace.append({"agent": "communication", "phase": "inside_delivery",
                            "mode": "GEMINI_OR_TEMPLATE", "state": "OK" if worded else "SKIPPED",
                            "metrics": {k:v for k,v in delivery.items() if k.endswith(("_ai","_template")) or k in {"ai_worded","template_worded"}},
                            "duration_ms": None})
        else:
            reason = "EMAIL_DISABLED" if not s.cfg.email_enabled else "NON_WORKING_DAY"
            self.skip("delivery", reason)
            self.skip("communication", reason, "GEMINI_OR_TEMPLATE")
        self.step("reporting", ReportingAgent())
        return self.result()

    def result(self):
        s = self.state
        return {**s.counts, "errors": s.errors, "events": s.events, "skipped": s.skipped,
                "agent_trace": s.trace, "operational_summary": s.operational_summary}
