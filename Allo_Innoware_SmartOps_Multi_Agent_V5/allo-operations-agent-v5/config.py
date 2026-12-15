"""Validation and injectable, timezone-aware business clocks."""
from dataclasses import dataclass
from datetime import datetime,date,time,timedelta
from zoneinfo import ZoneInfo
import os,re
from schema import DEFAULTS
DAYS=("Mon","Tue","Wed","Thu","Fri","Sat","Sun")
IST=ZoneInfo("Asia/Kolkata")
def now_real():return datetime.now(IST)
def yes(v):
    if str(v).upper().strip() not in {"Y","N"}:raise ValueError(f"Expected Y/N: {v!r}")
    return str(v).upper().strip()=="Y"
def checked(v):return v is True or str(v).upper().strip()=="TRUE"
def email(v):
    v=str(v).strip().lower()
    if not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+",v):raise ValueError("Invalid email address")
    return v
def clock(v):
    if not re.fullmatch(r"\d{2}:\d{2}",str(v)):raise ValueError(f"Expected HH:MM: {v!r}")
    return time.fromisoformat(str(v))
def parse_stamp(v):
    t=datetime.fromisoformat(str(v))
    if t.tzinfo is None:raise ValueError("Naive datetime is not allowed")
    return t
def stamp(t):
    if t.tzinfo is None:raise ValueError("Naive datetime is not allowed")
    return t.astimezone(IST).isoformat(timespec="seconds")
def weekdays(s):
    result=set()
    for token in str(s).split(","):
        ends=token.strip().split("-")
        a=DAYS.index(ends[0].title())
        if len(ends)==1:result.add(a)
        elif len(ends)==2:
            b=DAYS.index(ends[1].title());result.update((a+i)%7 for i in range((b-a)%7+1))
        else:raise ValueError("Invalid Working_Days")
    return frozenset(result)
@dataclass(frozen=True)
class Settings:
    manager:str; leadership:str; tz:ZoneInfo; days:frozenset; holidays:frozenset
    reminder:time; manager_alert:time; daily_alert:time; nudge_hours:int; escalation_hours:int
    weekly_day:int; weekly_enabled:bool; regex:str; duplicate_policy:str; strict_daily:bool; roll_portal:bool
    email_enabled:bool; test_mode:bool; override:str; ai_enabled:bool; max_items:int; ttl:int
    recovery_minutes:int; max_attempts:int; gemini_model:str; gemini_timeout:int
    recovery_policy:str; manual_review:bool; attempt_budget:int; allowed_domains:frozenset; heartbeat_minutes:int; ai_context_mode:str; run_budget_seconds:int
    @classmethod
    def from_rows(cls,rows):
        d={str(r["Key"]):str(r["Value"]).strip() for r in rows}
        if len(d)!=len(rows) or set(d)!=set(DEFAULTS):raise ValueError("Config contains missing, unknown or duplicate keys")
        mh,lh=int(d["Manager_Reminder_After_Hours"]),int(d["Leadership_Escalation_After_Hours"])
        if not 0<mh<lh:raise ValueError("Require 0 < nudge < escalation")
        policy=d["Duplicate_Ticket_Policy"].upper()
        if policy not in {"WARN","REJECT"}:raise ValueError("Duplicate_Ticket_Policy must be WARN or REJECT")
        re.compile(d["Ticket_Regex"])
        override=d["Test_Now_Override"]
        test=yes(d["Test_Mode"])
        if override and not test:raise ValueError("Clock override only allowed in Test_Mode")
        if override:parse_stamp(override)
        tz=ZoneInfo(d["Timezone"])
        if tz.key!="Asia/Kolkata":raise ValueError("Allo requires Asia/Kolkata timezone")
        vals=[int(d[k]) for k in ("Max_Items_Per_Email","Lock_TTL_Minutes","Pending_Recovery_Minutes","Max_Send_Attempts","Gemini_Timeout_Seconds")]
        if not (1<=vals[0]<=100 and 1<=vals[1]<=60 and vals[2]>=15 and 1<=vals[3]<=3 and vals[4]==10):raise ValueError("Config numeric bounds invalid")
        recovery=d["Recovery_Policy"].upper()
        if recovery not in {"RETRY_ONCE","MANUAL_REVIEW"}:raise ValueError("Invalid Recovery_Policy")
        budget=int(d["Max_Delivery_Attempts_Per_Run"]);heartbeat=int(d["Health_Heartbeat_Minutes"]);run_budget=int(d["Run_Time_Budget_Seconds"])
        if not 1<=budget<=30 or not 10<=heartbeat<=1440 or not 1<=run_budget<=360:raise ValueError("Invalid attempt budget, heartbeat or run time budget")
        if run_budget>=vals[1]*60:raise ValueError("Run time budget must be shorter than lock TTL")
        domains=frozenset(x.strip().lower() for x in d["Allowed_Recipient_Domains"].split(",") if x.strip())
        if any(not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}",x) for x in domains):raise ValueError("Invalid recipient domain")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+",d["Gemini_Model"]):raise ValueError("Invalid Gemini model")
        ai_context=d["AI_Context_Mode"].upper()
        if ai_context not in {"MINIMAL","REDACTED"}:raise ValueError("Invalid AI_Context_Mode")
        return cls(email(d["Manager_Email"]),email(d["Leadership_Email"]),tz,weekdays(d["Working_Days"]),
          frozenset(date.fromisoformat(x.strip()) for x in d["Holidays"].split(",") if x.strip()),
          clock(d["Employee_Reminder_Time"]),clock(d["Manager_Alert_Time"]),clock(d["Daily_Task_Manager_Alert_Time"]),
          mh,lh,DAYS.index(d["Weekly_Digest_Day"].title()),yes(d["Weekly_Digest_Enabled"]),d["Ticket_Regex"],policy,
          yes(d["Require_Daily_Drive_Link"]),yes(d["Roll_Portal_Due_Date"]),yes(d["Email_Enabled"]),test,override,
          yes(d["AI_Enabled"]),*vals[:4],d["Gemini_Model"],vals[4],recovery,yes(d["Manual_Review_Enabled"]),budget,domains,heartbeat,ai_context,run_budget)
    def working(self,d):return d.weekday() in self.days and d not in self.holidays
    def at(self,d,t):return datetime.combine(d,t,self.tz)
    def now(self):return parse_stamp(self.override).astimezone(self.tz) if self.override else datetime.now(self.tz)
    def next_working(self,d):
        while not self.working(d):d+=timedelta(days=1)
        return d
    def roll(self,t):
        return t if self.working(t.date()) else self.at(self.next_working(t.date()),self.reminder)
    def recipient(self,logical):
        if self.test_mode:return email(os.getenv("TEST_EMAIL_RECIPIENT",""))
        if not yes(os.getenv("ALLOW_LIVE_EMAIL","N")):raise ValueError("Live mail requires ALLOW_LIVE_EMAIL=Y")
        if logical.endswith(("@example.com","@example.org","@example.net")):raise ValueError("Replace dummy email addresses")
        logical=email(logical)
        if self.allowed_domains and logical.rsplit("@",1)[1] not in self.allowed_domains:raise ValueError("Recipient domain blocked by allowlist")
        return logical
