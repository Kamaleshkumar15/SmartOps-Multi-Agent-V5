"""Pure escalation policy: highest applicable stage wins. No IO or AI."""
from datetime import timedelta
from config import parse_stamp,DAYS
from cycles import due_at
from schema import FLAGS
def thresholds(c,t,cfg):
    initial=max(due_at(c,cfg),cfg.at(c.due,cfg.daily_alert if t.frequency==1 else cfg.manager_alert))
    # Initial alert must wait until a working morning when its scheduled day is excluded.
    initial=cfg.roll(initial)
    anchor=c.manager_alert_at or initial
    return {"EMPLOYEE_REMINDER":cfg.roll(cfg.at(c.due,cfg.reminder)),"MANAGER_ALERT":initial,
            "MANAGER_REMINDER":cfg.roll(anchor+timedelta(hours=cfg.nudge_hours)),
            "LEADERSHIP_ESCALATION":cfg.roll(anchor+timedelta(hours=cfg.escalation_hours))}
def action(c,t,row,cfg,now):
    if not t.active or c.completed_at or c.escalated_at or not cfg.working(now.date()):return None
    times=thresholds(c,t,cfg)
    # When an outage spans multiple deadlines, do not send lower stages afterward.
    if now>=times["LEADERSHIP_ESCALATION"]:return None if row[FLAGS["LEADERSHIP_ESCALATION"]] else "LEADERSHIP_ESCALATION"
    if now>=times["MANAGER_REMINDER"] and not c.acknowledged_at:
        return None if row[FLAGS["MANAGER_REMINDER"]] else "MANAGER_REMINDER"
    if now>=times["MANAGER_ALERT"] and now>due_at(c,cfg):
        return None if c.manager_alert_at or row[FLAGS["MANAGER_REMINDER"]] else "MANAGER_ALERT"
    if now.date()==c.due and now>=times["EMPLOYEE_REMINDER"] and c.status=="Pending":
        return None if row[FLAGS["EMPLOYEE_REMINDER"]] else "EMPLOYEE_REMINDER"
    return None
def week_bucket(now):
    iso=now.date().isocalendar();return f"{iso.year}-W{iso.week:02d}"
def weekly_due(c,cfg,now):
    if not cfg.weekly_enabled or not c.escalated_at or c.completed_at or not cfg.working(now.date()):return False
    monday=now.date()-timedelta(days=now.weekday());scheduled=cfg.next_working(monday+timedelta(days=cfg.weekly_day))
    return now.date()>=scheduled and now>=cfg.at(scheduled,cfg.reminder) and week_bucket(c.escalated_at)!=week_bucket(now)
def stages(cfg):
    return [
      ["Employee reminder",cfg.reminder.strftime("%H:%M"),"Pending on due date","One consolidated employee digest; time to act"],
      ["Manager alert",cfg.manager_alert.strftime("%H:%M")+" / "+cfg.daily_alert.strftime("%H:%M"),"Past due, open","Same-day intervention; daily gets longer"],
      ["Manager nudge",f"+{cfg.nudge_hours}h","Open and unacknowledged","Fair acknowledgement window"],
      ["Leadership escalation",f"+{cfg.escalation_hours}h","Still open even if acknowledged","Leadership visibility; completed always cancels"],
      ["Weekly digest",DAYS[cfg.weekly_day],"Open escalated items from earlier weeks","Grouped summary, no repeated individual alerts"],
    ]
