"""Read-only operational health summary, derived from authoritative Sheet rows."""
from collections import Counter
from config import parse_stamp,now_real,stamp
def health_report(snap,cfg,clock=None):
    now=clock or now_real();runs=snap.rows("Run_Log");alerts=snap.rows("Alert_Log")
    statuses=Counter(r["Send_Status"] for r in alerts)
    task_status=Counter(r["Status"] for r in snap.rows("Task_Tracker"))
    completed=[r for r in runs if r["Finished"]]
    latest=max(completed,key=lambda r:parse_stamp(r["Finished"])) if completed else None
    lag=round((now-parse_stamp(latest["Finished"])).total_seconds()/60,2) if latest else None
    backlog=statuses["PENDING"]+statuses["RETRY_READY"]+statuses["MANUAL_READY"]
    attention=statuses["REVIEW_REQUIRED"]+statuses["FAILED"]
    critical=bool(attention or (lag is not None and lag>cfg.heartbeat_minutes) or (latest and latest["Outcome"]=="ATTENTION"))
    return {"as_of":stamp(now),"health":"ATTENTION" if critical else "NOT_RUN" if latest is None else "OK",
            "last_finished":latest["Finished"] if latest else None,"heartbeat_age_minutes":lag,
            "last_outcome":latest["Outcome"] if latest else None,"tasks":dict(task_status),"delivery_states":dict(statuses),
            "delivery_backlog":backlog,"needs_review":attention,
            "invalid_proof":sum(r["Proof_Valid"]=="N" for r in snap.rows("Task_Tracker")),
            "test_mode":cfg.test_mode,"email_enabled":cfg.email_enabled,
            "awaiting_review_commands":sum(not r["Result"] for r in snap.rows("Delivery_Review"))}
