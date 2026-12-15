"""Owner-approved, one-time reconciliation of uncertain/failed deliveries.

The audit is append-only by policy. Never assume a sent email is recalled or a
manager has read it. Evidence is owner attestation, not autonomous verification.
"""
from collections import Counter
from config import checked,stamp,parse_stamp
from schema import FLAGS
from datetime import timedelta
import re

def set_sent(entry,rows,sent_at):
    """Record confirmed/attested acceptance without reopening completed tasks."""
    entry.update(Send_Status="SENT",Sent_At=sent_at,Error="",Failure_Class="")
    flag=FLAGS.get(entry["Alert_Type"])
    for row in rows:
        if flag and not row[flag]:
            row[flag]=sent_at
            if flag=="Leadership_Escalated_At" and not row["Completed_At"]:
                row["Status"]="Escalated"

def apply_reviews(snap,cfg,now):
    if not cfg.manual_review:return 0,[]
    applied=0;events=[]
    commands=snap.rows("Delivery_Review")
    counts=Counter(str(r["Command_ID"]) for r in commands)
    ledger={r["Alert_ID"]:r for r in snap.rows("Alert_Log")}
    cycles={r["Cycle_ID"]:r for r in snap.rows("Task_Tracker")}
    for command in commands:
        if command["Result"] or not checked(command["Approved"]):continue
        cid=str(command["Command_ID"])
        def finish(result,message):
            command.update(Result=result,Processed_At=stamp(now),Message=message)
        evidence=str(command["Evidence"]).strip()
        action=str(command["Action"]).upper().strip()
        entry=ledger.get(str(command["Alert_ID"]))
        if not re.fullmatch(r"[A-Za-z0-9_-]{3,80}",cid) or counts[cid]!=1:
            finish("REJECTED","Command_ID must be unique and contain 3–80 safe characters.");continue
        if len(evidence)<12 or len(evidence)>500:
            finish("REJECTED","Provide a 12–500 character non-sensitive evidence/reason.");continue
        if entry is None:
            finish("REJECTED","Unknown Alert_ID.");continue
        if entry["Send_Status"] not in {"FAILED","REVIEW_REQUIRED"}:
            finish("REJECTED","Only a failed or review-required delivery can be reconciled.");continue
        if str(cfg.test_mode)!=str(entry["Test_Mode"]):
            finish("REJECTED","Test/live configuration does not match original delivery.");continue
        if action=="CONFIRM_SENT":
            if entry["Failure_Class"]!="UNKNOWN" or not entry["Last_Attempt_At"] or not entry["Delivered_Cycle_IDs"]:
                finish("REJECTED","Only uncertain attempted delivery with a recorded subset may be confirmed.");continue
            ids=str(entry["Delivered_Cycle_IDs"]).split(",")
            if any(x not in cycles for x in ids):
                finish("REJECTED","Delivery subset contains an unknown cycle.");continue
            sent_at=stamp(parse_stamp(entry["Last_Attempt_At"]))
            set_sent(entry,[cycles[x] for x in ids],sent_at)
        elif action=="RETRY_ONCE":
            if checked(entry["Manual_Retry_Used"]):
                finish("REJECTED","A manually approved retry has already been allocated.");continue
            # The owner has checked that the message did not arrive, or explicitly
            # accepts duplicate risk. The engine will revalidate every item.
            entry.update(Send_Status="MANUAL_READY",Manual_Retry_Used=True,Error="")
        elif action=="CANCEL":
            entry.update(Send_Status="CANCELLED",Error="Owner cancelled; historical acceptance may remain uncertain.")
        else:
            finish("REJECTED","Unsupported action.");continue
        entry.update(Resolution_Note=evidence,Resolved_At=stamp(now),Last_Review_ID=cid)
        finish("APPLIED",f"{action}: {entry['Send_Status']}")
        applied+=1;events.append(f"Review {cid}: {action} {entry['Alert_ID']}")
    return applied,events
