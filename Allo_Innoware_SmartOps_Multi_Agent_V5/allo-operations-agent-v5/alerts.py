"""Deterministic grouping plus two-phase persistent outbox with bounded crash recovery."""
import hashlib
from time import monotonic
from collections import defaultdict
from datetime import timedelta
from config import stamp,parse_stamp
from models import Cycle,AlertRecord
from cycles import due_at
from sla import action,weekly_due,week_bucket
from schema import FLAGS
from ai_writer import write_email
from mailer import SafeRetry,DeliveryUnknown
from delivery_review import set_sent
PRIORITY={"LEADERSHIP_ESCALATION":0,"MANAGER_REMINDER":1,"MANAGER_ALERT":2,"EMPLOYEE_REMINDER":3,"WEEKLY_DIGEST":4}
def logical_recipient(kind,t,cfg):
    return t.employee_email if kind=="EMPLOYEE_REMINDER" else cfg.leadership if kind in {"LEADERSHIP_ESCALATION","WEEKLY_DIGEST"} else t.manager_email
def context(rows,sheet,cfg,now):
    index={r["Cycle_ID"]:i+2 for i,r in enumerate(sheet.rows("Task_Tracker"))}
    return {"items":[{"employee":r["Employee"],"task":r["Task_Name"],"cycle":r["Cycle_ID"],"due":r["Cycle_Due_Date"]+" "+r["Due_Time"],"status":r["Status"],
                      "hours_overdue":round(max(0,(now-due_at(Cycle.from_row(r),cfg)).total_seconds()/3600),1),
                      "link":f"{sheet.url}#gid={sheet.tracker_gid}&range=A{index[r['Cycle_ID']]}"}
                     for r in sorted(rows,key=lambda x:(x["Employee"],x["Cycle_ID"]))],"count":len(rows)}
class ContextSheet:
    def __init__(self,snap,repo):self.snap=snap;self.url=repo.url;self.tracker_gid=repo.tracker_gid
    def rows(self,n):return self.snap.rows(n)
def plan(snap,tasks,cfg,now):
    ledger=[]
    for r in snap.rows("Alert_Log"):
        rec=AlertRecord.from_row(r)
        if rec.status!="DEMO_SEEDED":ledger.append((rec,str(r["Date_Bucket"])))
    blocked={(rec.kind,cid,b if rec.kind=="WEEKLY_DIGEST" else "") for rec,b in ledger for cid in rec.cycle_ids}
    groups=defaultdict(list)
    for r in snap.rows("Task_Tracker"):
        c=Cycle.from_row(r);t=tasks[c.task_id];kind=action(c,t,r,cfg,now)
        if not kind and t.active and weekly_due(c,cfg,now):kind="WEEKLY_DIGEST"
        if not kind:continue
        bucket=week_bucket(now) if kind=="WEEKLY_DIGEST" else now.date().isoformat()
        if (kind,c.id,bucket if kind=="WEEKLY_DIGEST" else "") not in blocked:
            groups[(kind,logical_recipient(kind,t,cfg),bucket)].append(r)
    for (kind,recipient,bucket),rows in sorted(groups.items(),key=lambda item:(PRIORITY[item[0][0]],item[0][1],item[0][2])):
        rows=sorted(rows,key=lambda r:r["Cycle_ID"])
        for i in range(0,len(rows),cfg.max_items):
            chunk=rows[i:i+cfg.max_items];ids=tuple(r["Cycle_ID"] for r in chunk)
            key="|".join([kind,recipient,",".join(ids),bucket])
            yield kind,recipient,bucket,key,chunk
def eligible(entry,row,t,cfg,now):
    c=Cycle.from_row(row)
    if c.completed_at or not t.active or not cfg.working(now.date()):return False
    if logical_recipient(entry["Alert_Type"],t,cfg)!=entry["Recipient"]:return False
    if entry["Alert_Type"]=="WEEKLY_DIGEST":return weekly_due(c,cfg,now) and entry["Date_Bucket"]==week_bucket(now)
    return action(c,t,row,cfg,now)==entry["Alert_Type"]
def run_alerts(snap,repo,tasks,cfg,now,mailer,guard,writer=write_email,deadline=None,planned=None):
    """Priority queue; strict attempt budget. Each send is preceded by a durable reservation."""
    metrics={"Emails_Sent":0,"Delivery_Attempts":0,"Deferred_Digests":0,"AI_Generated":0,"Template_Generated":0}
    errors=[];events=[]
    deadline=deadline if deadline is not None else monotonic()+cfg.run_budget_seconds
    def exhausted():return metrics["Delivery_Attempts"]>=cfg.attempt_budget or monotonic()>=deadline
    if not cfg.email_enabled or not cfg.working(now.date()):return metrics,errors,events
    view=ContextSheet(snap,repo);idx={r["Cycle_ID"]:r for r in snap.rows("Task_Tracker")}
    transport="SIMULATED" if getattr(mailer,"is_simulated",False) else "SMTP"
    def commit():guard();repo.commit(snap)
    def message(kind,rows):
        msg=writer(kind,context(rows,view,cfg,now),cfg)
        metrics["AI_Generated" if msg["generated_by"]=="AI" else "Template_Generated"]+=1
        return msg
    def hold(entry,reason,unknown=True):
        entry.update(Send_Status="REVIEW_REQUIRED",Error=reason,Failure_Class="UNKNOWN" if unknown else "ROUTING")
        commit();errors.append(f"{entry['Alert_ID']}: {reason}")
    def deliver(entry,fresh=False):
        status=entry["Send_Status"];attempts=int(entry["Attempts"] or 0)
        manual=status=="MANUAL_READY"
        if manual and not cfg.manual_review:
            metrics["Deferred_Digests"]+=1;return
        uncertain=(entry["Failure_Class"]=="UNKNOWN" or (status=="PENDING" and attempts>0 and not fresh))
        # Do not touch a fresh uncertain reservation before the hold period.
        if status=="PENDING" and attempts and not fresh:
            last=parse_stamp(entry["Last_Attempt_At"])
            if now-last<timedelta(minutes=cfg.recovery_minutes):return
        ids=str(entry["Cycle_IDs"]).split(",")
        rows=[idx[i] for i in ids if i in idx and eligible(entry,idx[i],tasks[idx[i]["Task_ID"]],cfg,now)]
        if not rows:
            if uncertain:hold(entry,"Previously attempted delivery is uncertain and no longer eligible")
            else:entry.update(Send_Status="CANCELLED",Error="No still-eligible cycles");commit()
            return
        try:
            actual=cfg.recipient(entry["Recipient"])
            if actual!=entry["Actual_Recipient"] or str(cfg.test_mode)!=str(entry["Test_Mode"]) or transport!=entry["Transport"]:
                raise ValueError("Recipient, test mode or transport changed")
        except ValueError:
            hold(entry,"Delivery routing changed; verify current recipient",uncertain);return
        current_ids={r["Cycle_ID"] for r in rows}
        prior_ids=set(str(entry["Delivered_Cycle_IDs"]).split(",")) if entry["Delivered_Cycle_IDs"] else set()
        recovery=False
        if uncertain and not manual:
            if (cfg.recovery_policy=="MANUAL_REVIEW" or int(entry["Recovery_Count"] or 0)
                or attempts>=cfg.max_attempts or entry["Manual_Retry_Used"] is True
                or (prior_ids and prior_ids!=current_ids)):
                hold(entry,"Uncertain delivery; reconcile the recorded attempt before any resend");return
            recovery=True
        if exhausted():
            metrics["Deferred_Digests"]+=1;return
        if not manual and attempts>=cfg.max_attempts:
            entry.update(Send_Status="FAILED",Error="Safe retry budget exhausted",Failure_Class="SAFE_REJECT");commit();return
        # Rebuild if eligibility changed, or manual review was explicitly approved.
        if current_ids!=set(ids) or manual:
            msg=message(entry["Alert_Type"],rows)
            entry.update(Subject=msg["subject"],Body_Text=msg["body_text"],Body_HTML=msg["body_html"],Generated_By=msg["generated_by"])
        if recovery:
            entry["Recovery_Count"]=1
            if not entry["Subject"].endswith(" (re-sent)"):entry["Subject"]+=" (re-sent)"
        if manual and not entry["Subject"].endswith(" (review retry)"):entry["Subject"]+=" (review retry)"
        entry["Delivered_Cycle_IDs"]=",".join(r["Cycle_ID"] for r in rows)
        limit=attempts+1 if manual or recovery else cfg.max_attempts
        while int(entry["Attempts"] or 0)<limit:
            if exhausted():
                entry["Send_Status"]="RETRY_READY";commit();metrics["Deferred_Digests"]+=1;return
            entry["Attempts"]=int(entry["Attempts"] or 0)+1
            entry["Last_Attempt_At"]=stamp(now);entry["Send_Status"]="PENDING"
            # A crash after this commit and before the outcome is always ambiguous.
            entry["Failure_Class"]="UNKNOWN";commit();guard()
            metrics["Delivery_Attempts"]+=1
            try:mailer.send(entry["Actual_Recipient"],entry["Subject"],entry["Body_Text"],entry["Alert_ID"],entry["Body_HTML"])
            except SafeRetry as error:
                entry["Error"]=str(error)[:180]
                if uncertain or recovery:
                    hold(entry,"Earlier attempt remains uncertain despite rejection of this retry");return
                entry["Failure_Class"]="SAFE_REJECT"
                if manual or int(entry["Attempts"])>=limit:
                    entry["Send_Status"]="FAILED";commit();errors.append(f"{entry['Alert_ID']}: SMTP rejected");return
                entry["Send_Status"]="RETRY_READY";commit();continue
            except Exception as error:
                entry["Error"]="Uncertain delivery: "+type(error).__name__
                if manual or recovery or cfg.recovery_policy=="MANUAL_REVIEW":
                    hold(entry,entry["Error"]);return
                commit();errors.append(entry["Error"]);return
            set_sent(entry,rows,stamp(now));commit()
            metrics["Emails_Sent"]+=1;events.append(f"Sent {entry['Alert_Type']} {entry['Alert_ID']} ({len(rows)} cycles)");return
    # Queue both existing reservations and new groups; leadership always wins over lower stages.
    queue=[(PRIORITY[e["Alert_Type"]],0,e["Timestamp"],e) for e in snap.rows("Alert_Log") if e["Send_Status"] in {"PENDING","RETRY_READY","MANUAL_READY"}]
    queue.extend((PRIORITY[kind],1,key,(kind,recipient,bucket,key,rows)) for kind,recipient,bucket,key,rows in (plan(snap,tasks,cfg,now) if planned is None else planned))
    for _,fresh,_,payload in sorted(queue,key=lambda x:(x[0],x[1],str(x[2]))):
        if not fresh:
            deliver(payload);continue
        if exhausted():
            metrics["Deferred_Digests"]+=1;continue
        kind,recipient,bucket,key,rows=payload
        # Re-evaluate after higher-priority sends in this run.
        rows=[r for r in rows if eligible({"Alert_Type":kind,"Recipient":recipient,"Date_Bucket":bucket},r,tasks[r["Task_ID"]],cfg,now)]
        if not rows:continue
        # Recompute identity if a subset was superseded within this run.
        key="|".join([kind,recipient,",".join(sorted(r["Cycle_ID"] for r in rows)),bucket])
        try:actual=cfg.recipient(recipient)
        except ValueError as error:errors.append(str(error));continue
        msg=message(kind,rows)
        entry=snap.append("Alert_Log",{"Alert_ID":hashlib.sha256(key.encode()).hexdigest()[:32],"Timestamp":stamp(now),"Alert_Type":kind,"Dedup_Key":key,
          "Cycle_IDs":",".join(r["Cycle_ID"] for r in rows),"Recipient":recipient,"Actual_Recipient":actual,"Subject":msg["subject"],"Generated_By":msg["generated_by"],"Send_Status":"PENDING",
          "Body_Text":msg["body_text"],"Body_HTML":msg["body_html"],"Attempts":0,"Recovery_Count":0,"Date_Bucket":bucket,"Test_Mode":str(cfg.test_mode),"Transport":transport,"Manual_Retry_Used":False})
        commit();deliver(entry,True)
    return metrics,errors,events
