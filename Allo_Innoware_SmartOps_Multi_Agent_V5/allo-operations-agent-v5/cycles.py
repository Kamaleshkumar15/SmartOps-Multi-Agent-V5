"""Pure recurrence and status functions. No network, clocks or mutable repository access."""
from datetime import timedelta
from models import Cycle,Task
from schema import SCHEMAS
RANK={"Scheduled":0,"Pending":1,"Overdue":2,"Escalated":3,"Completed":4}
def due_at(c,cfg):return cfg.at(c.due,c.due_time)
def status_at(c,cfg,now):
    if c.completed_at:return "Completed"
    proposed="Escalated" if c.escalated_at else "Overdue" if now>due_at(c,cfg) else "Pending" if now.date()==c.due else "Scheduled"
    return max((c.status,proposed),key=RANK.get)
def effective(task,nominal,cfg):
    if (task.frequency==1 and task.working_only) or (task.frequency!=1 and cfg.roll_portal):
        return cfg.next_working(nominal)
    return nominal
def next_nominal(task,previous,cfg):
    d=previous+timedelta(days=task.frequency)
    return cfg.next_working(d) if task.frequency==1 and task.working_only else d
def generate_cycles(tasks,rows,cfg,now):
    """Return new rows and skipped-cycle notes. Only the most recent due period is created after downtime."""
    existing={};latest={};ids=set()
    for r in rows:
        c=Cycle.from_row(r)
        if c.id in ids:raise ValueError(f"Duplicate cycle {c.id}")
        if c.task_id not in tasks:raise ValueError(f"Orphan cycle {c.id}")
        ids.add(c.id)
        if c.task_id not in latest or c.cadence>latest[c.task_id].cadence:latest[c.task_id]=c
    new=[];skipped=[]
    for key,t in tasks.items():
        if not t.active:continue
        old=latest.get(key)
        if old and not old.completed_at:continue
        nominal=next_nominal(t,old.cadence,cfg) if old else t.start
        if t.frequency==1 and t.working_only:nominal=cfg.next_working(nominal)
        # Keep only the most recent effective due period at or before today, or next future cycle.
        missed=0
        while effective(t,next_nominal(t,nominal,cfg),cfg)<=now.date():
            nominal=next_nominal(t,nominal,cfg);missed+=1
        d=effective(t,nominal,cfg);cid=f"{key}|{d}"
        if cid in ids:continue
        r={h:"" for h in SCHEMAS["Task_Tracker"]}
        r.update(Cycle_ID=cid,Task_ID=key,Task_Name=t.name,Employee=t.employee,Cycle_Due_Date=d.isoformat(),Cadence_Date=nominal.isoformat(),
                 Due_Time=t.due_time.strftime("%H:%M"),Status="Scheduled",Proof_Required=t.proof,Days_Overdue=0,Done=False,Manager_Acknowledged=False)
        r["Status"]=status_at(Cycle.from_row(r),cfg,now)
        r["Days_Overdue"]=max(0,(now.date()-d).days)
        new.append(r);ids.add(cid)
        if missed:skipped.append(f"{key}: skipped {missed} obsolete periods; kept {d}")
    return new,skipped
def refresh_statuses(rows,cfg,now):
    """Return patches only; Completed status and days-late are preserved."""
    patches=[]
    for r in rows:
        c=Cycle.from_row(r)
        if c.completed_at:continue
        changes={"Status":status_at(c,cfg,now),"Days_Overdue":max(int(r["Days_Overdue"] or 0),(now.date()-c.due).days,0)}
        patches.append((c.id,{k:v for k,v in changes.items() if r[k]!=v}))
    return patches
