"""Preflight and invariant checks. No secrets returned by health diagnostics."""
from collections import Counter
from config import parse_stamp
from schema import FLAGS
from models import AlertRecord

STATUSES={"PENDING","RETRY_READY","MANUAL_READY","REVIEW_REQUIRED","SENT","FAILED","CANCELLED","DEMO_SEEDED"}
def validate_ledger(snap):
    ids=set();keys=set();memberships=set();cycles={r["Cycle_ID"] for r in snap.rows("Task_Tracker")}
    for r in snap.rows("Alert_Log"):
        a=AlertRecord.from_row(r)
        if not a.id or a.id in ids or not a.dedup_key or a.dedup_key in keys:raise ValueError("Duplicate or blank alert identity/dedup key")
        if a.kind not in set(FLAGS)|{"WEEKLY_DIGEST"} or a.status not in STATUSES:raise ValueError("Invalid alert type/status")
        if any(x not in cycles for x in a.cycle_ids):raise ValueError("Alert references missing cycle")
        if a.status=="SENT" and not r["Sent_At"]:raise ValueError("SENT alert missing confirmation time")
        attempts=int(r["Attempts"] or 0)
        if attempts<0 or (attempts and not r["Last_Attempt_At"]):raise ValueError("Invalid attempt count or timestamp")
        if r["Last_Attempt_At"]:parse_stamp(r["Last_Attempt_At"])
        if r["Sent_At"]:parse_stamp(r["Sent_At"])
        delivered=set(str(r["Delivered_Cycle_IDs"]).split(",")) if r["Delivered_Cycle_IDs"] else set()
        if delivered-set(a.cycle_ids):raise ValueError("Delivered subset is not in original reservation")
        if a.status!="DEMO_SEEDED":
            for cid in a.cycle_ids:
                membership=(a.kind,cid,r["Date_Bucket"] if a.kind=="WEEKLY_DIGEST" else "")
                if membership in memberships:raise ValueError("Duplicate cycle-stage membership")
                memberships.add(membership)
        ids.add(a.id);keys.add(a.dedup_key)

def before_live(snap,tasks,cfg,mailer):
    if cfg.test_mode:return
    if mailer is not None and getattr(mailer,"is_simulated",False):raise ValueError("Recording transport cannot run in live mode")
    if not cfg.email_enabled:return
    if any(t.active and t.id.startswith(("DEMO-","QA-")) for t in tasks.values()):raise ValueError("Disable synthetic tasks; provision a fresh production Sheet")
    if any(r["Transport"]=="SIMULATED" or str(r["Test_Mode"]).lower()=="true" for r in snap.rows("Alert_Log")):
        raise ValueError("Test history cannot be promoted to production. Provision a fresh Sheet.")
    # Check the entire active routing configuration, before reserving any email.
    for t in tasks.values():
        if t.active:cfg.recipient(t.employee_email);cfg.recipient(t.manager_email)
    cfg.recipient(cfg.leadership)
