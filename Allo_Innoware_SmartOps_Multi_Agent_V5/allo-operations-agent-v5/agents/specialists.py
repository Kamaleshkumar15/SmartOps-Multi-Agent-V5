"""Bounded agents operating on one leased in-memory Sheet snapshot.

All dependencies are explicit. Only DeliveryAgent can use the SMTP port and only
CommunicationAgent can call the wording provider. The policy never calls Gemini.
"""
from collections import Counter
from agents.contracts import WorkflowState
from agents.communication import CommunicationAgent
from insights import build_tasks, reconcile
from safety import validate_ledger, before_live
from cycles import generate_cycles, refresh_statuses
from completion import process_acknowledgements, process_proofs
from delivery_review import apply_reviews
from alerts import plan, run_alerts
from mailer import GmailMailer

class IntegrityAgent:
    def run(self, state: WorkflowState) -> dict:
        state.tasks = build_tasks(state.snapshot, state.cfg)
        validate_ledger(state.snapshot)
        before_live(state.snapshot, state.tasks, state.cfg, state.mailer)
        findings = reconcile(state.snapshot, state.tasks, state.cfg)
        counts = Counter(f["severity"] for f in findings)
        # Fail closed before task writes or mail if a real integrity violation is found.
        if counts["ERROR"]:
            codes = sorted({f["code"] for f in findings if f["severity"] == "ERROR"})
            raise ValueError("Integrity audit blocked workflow: " + ", ".join(codes))
        return {"tasks": len(state.tasks), "warnings": counts["WARN"], "info": counts["INFO"]}

class RecurrenceAgent:
    def run(self, state: WorkflowState) -> dict:
        rows, skipped = generate_cycles(state.tasks, state.snapshot.rows("Task_Tracker"), state.cfg, state.now)
        for row in rows:
            state.snapshot.append("Task_Tracker", row)
            state.events.append("Created " + row["Cycle_ID"])
        state.counts["Cycles_Created"] += len(rows)
        state.skipped.extend(skipped)
        return {"created": len(rows), "skipped_period_groups": len(skipped)}

class AcknowledgementAgent:
    def run(self, state: WorkflowState) -> dict:
        acked = process_acknowledgements(state.snapshot.rows("Task_Tracker"), state.tasks, state.now)
        state.events.extend("Acknowledged " + cid for cid in acked)
        return {"acknowledged": len(acked)}

class CompletionAgent:
    def run(self, state: WorkflowState) -> dict:
        completed, issues = process_proofs(state.snapshot.rows("Task_Tracker"), state.tasks, state.cfg, state.now)
        state.counts["Completions_Processed"] = len(completed)
        state.events.extend(issues + ["Completed " + cid for cid in completed])
        return {"completed": len(completed), "invalid_proofs": len(issues)}

class PendingMonitorAgent:
    def run(self, state: WorkflowState) -> dict:
        rows = state.snapshot.rows("Task_Tracker")
        byid = {r["Cycle_ID"]: r for r in rows}
        changed = 0
        for cid, patch in refresh_statuses(rows, state.cfg, state.now):
            if patch:
                byid[cid].update(patch)
                state.events.append(f"Updated {cid}: {patch}")
                changed += 1
        counts = Counter(r["Status"] for r in rows)
        return {"updated": changed, "pending": counts["Pending"], "overdue": counts["Overdue"],
                "scheduled": counts["Scheduled"], "escalated": counts["Escalated"]}

class DeliveryReviewAgent:
    def run(self, state: WorkflowState) -> dict:
        count, events = apply_reviews(state.snapshot, state.cfg, state.now)
        state.counts["Reviews_Applied"] = count
        state.events += events
        return {"reviews_applied": count}

class SLAPlannerAgent:
    def run(self, state: WorkflowState) -> dict:
        state.plans = list(plan(state.snapshot, state.tasks, state.cfg, state.now))
        kinds = Counter(kind for kind, *_ in state.plans)
        return {"digests": len(state.plans), "cycle_memberships": sum(len(p[4]) for p in state.plans),
                "employee_reminders": kinds["EMPLOYEE_REMINDER"], "manager_alerts": kinds["MANAGER_ALERT"],
                "manager_reminders": kinds["MANAGER_REMINDER"], "leadership_escalations": kinds["LEADERSHIP_ESCALATION"],
                "weekly_digests": kinds["WEEKLY_DIGEST"]}

class DeliveryAgent:
    def run(self, state: WorkflowState) -> dict:
        mailer = state.mailer if state.mailer is not None else GmailMailer()
        communication = CommunicationAgent(state.writer)
        metrics, errors, events = run_alerts(
            state.snapshot, state.repo, state.tasks, state.cfg, state.now, mailer,
            state.guard, communication, state.deadline, planned=state.plans)
        state.counts.update(metrics)
        state.errors.extend(errors)
        state.events.extend(events)
        return {"sent": metrics["Emails_Sent"], "attempts": metrics["Delivery_Attempts"],
                "deferred": metrics["Deferred_Digests"], "errors": len(errors),
                "ai_worded": metrics["AI_Generated"], "template_worded": metrics["Template_Generated"],
                **{kind.lower()+"_"+source.lower(): n for (kind,source),n in communication.profile_counts.items()}}

class ReportingAgent:
    def run(self, state: WorkflowState) -> dict:
        tracker = state.snapshot.rows("Task_Tracker")
        ledger = state.snapshot.rows("Alert_Log")
        statuses = Counter(r["Status"] for r in tracker)
        delivery_states = Counter(r["Send_Status"] for r in ledger)
        state.counts["Review_Required"] = delivery_states["REVIEW_REQUIRED"]
        state.operational_summary = {
            "scheduled": statuses["Scheduled"], "pending": statuses["Pending"], "overdue": statuses["Overdue"],
            "escalated": statuses["Escalated"], "completed": statuses["Completed"],
            "manager_unacknowledged": sum(bool(r["Manager_Alert_Sent_At"]) and not r["Acknowledged_At"]
                                          and not r["Completed_At"] for r in tracker),
            "delivery_review_required": delivery_states["REVIEW_REQUIRED"],
            "delivery_failed": delivery_states["FAILED"],
            "delivery_waiting": sum(delivery_states[k] for k in ("PENDING","RETRY_READY","MANUAL_READY")),
        }
        return dict(state.operational_summary)
