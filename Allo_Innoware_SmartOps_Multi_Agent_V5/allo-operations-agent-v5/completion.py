"""Proof and acknowledgement stamping. No external proof claims are made."""
from config import checked,stamp
from datetime import date
import re
from urllib.parse import urlsplit
def drive_link(v):
    return any(urlsplit(part).scheme=="https" and urlsplit(part).hostname in {"drive.google.com","docs.google.com"} and urlsplit(part).path not in {"","/"} for part in str(v).split())
def process_acknowledgements(rows,tasks,now):
    """Stamp review separately from completion; a manager cannot close a task by acknowledging it."""
    acked=[]
    for r in rows:
        t=tasks[r["Task_ID"]]
        if checked(r["Manager_Acknowledged"]) and not r["Acknowledged_At"] and (r["Manager_Alert_Sent_At"] or r["Manager_Reminder_Sent_At"] or r["Leadership_Escalated_At"]):
            r["Acknowledged_By"]=t.manager_email;r["Acknowledged_At"]=stamp(now);acked.append(r["Cycle_ID"])
    return acked

def process_proofs(rows,tasks,cfg,now):
    """Validate ticket/checkbox proof and stamp the immutable completion snapshot."""
    completed=[];events=[]
    used={(r["Task_ID"],str(r["Completion_Proof_Snapshot"]).strip()) for r in rows if r["Completed_At"] and r["Proof_Required"]=="TICKET"}
    for r in rows:
        t=tasks[r["Task_ID"]]
        if r["Completed_At"]:continue
        proof=str(r["Ticket_ID_or_Link"]).strip();valid="";message="";complete=False
        if r["Proof_Required"]=="TICKET" and proof:
            if not re.fullmatch(t.regex,proof):valid="N";message="Invalid ticket format. Check the configured regex."
            elif (t.id,proof) in used:
                valid="WARN" if cfg.duplicate_policy=="WARN" else "N";message="Ticket already used on a completed cycle of this task."
                complete=valid=="WARN"
            else:valid="Y";complete=True
        elif r["Proof_Required"]=="CHECKBOX" and checked(r["Done"]):
            if cfg.strict_daily and not drive_link(r["Remarks"]):valid="N";message="Paste an HTTPS Google Drive/Docs proof link in Remarks."
            else:valid="Y";complete=True;proof="CHECKBOX=TRUE | "+str(r["Remarks"])
        r["Proof_Valid"]=valid;r["Validation_Message"]=message
        if complete:
            r.update(Status="Completed",Completed_By=r["Employee"],Completed_At=stamp(now),Completion_Proof_Snapshot=proof,
                     Days_Late=max(0,(now.date()-date.fromisoformat(r["Cycle_Due_Date"])).days))
            from cycles import due_at
            from models import Cycle
            delay=(now-due_at(Cycle.from_row(r),cfg)).total_seconds()/3600
            r["Completion_Delay_Hours"]=round(max(0,delay),3);r["On_Time"]="Y" if delay<=0 else "N"
            if r["Proof_Required"]=="TICKET":used.add((t.id,proof))
            completed.append(r["Cycle_ID"])
        elif valid=="N":events.append(f"Invalid proof: {r['Cycle_ID']}")
    return completed,events

def process(rows,tasks,cfg,now):
    """Compatibility entrypoint for prior V3/V4 modules."""
    acked=process_acknowledgements(rows,tasks,now)
    completed,events=process_proofs(rows,tasks,cfg,now)
    return completed,acked,events
