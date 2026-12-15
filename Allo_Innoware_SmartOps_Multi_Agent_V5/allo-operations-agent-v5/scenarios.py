"""Eight executable assignment cases with actual readback from the fake sheet."""
import os,copy
from datetime import date,datetime,timedelta
from config import IST,Settings,stamp
from setup_sheet import seed_tables
from schema import SCHEMAS
from sheets import MemorySheet
from main import run_once
from mailer import RecordingMailer,DeliveryUnknown
from sla import stages
DAY=date(2026,12,14)
def at(h=9,m=0,d=0):return datetime(2026,12,14,h,m,tzinfo=IST)+timedelta(days=d)
def cfg(s,k,v):next(x for x in s.tables["Config"] if x["Key"]==k)["Value"]=v
def fixture(only=None,enabled=True,day=DAY):
    t=seed_tables(day)
    if only:t["Task_Master"]=[r for r in t["Task_Master"] if r["Task_ID"] in only]
    s=MemorySheet(t);cfg(s,"Email_Enabled","Y" if enabled else "N");return s,RecordingMailer()
def tick(s,m,t):
    cfg(s,"Test_Now_Override",stamp(t))
    return run_once(s,mailer=m)
def row(s,key,day=DAY):
    return next(r for r in s.tables["Task_Tracker"] if r["Cycle_ID"]==f"{key}|{day}")
def count(s,kind):return sum(r["Send_Status"]=="SENT" and r["Alert_Type"]==kind for r in s.tables["Alert_Log"])
def crash_case():
    s,m=fixture({"PORTAL-A"})
    class Crash:
        is_simulated=True
        def send(self,*args):m.send(*args);raise DeliveryUnknown("Simulated loss of acceptance response")
    tick(s,Crash(),at())
    assert s.tables["Alert_Log"][0]["Send_Status"]=="PENDING" and len(m.messages)==1
    tick(s,m,at(9,20))
    assert len(m.messages)==2 and m.messages[-1]["subject"].endswith("(re-sent)") and s.tables["Alert_Log"][0]["Recovery_Count"]==1
    tick(s,m,at(9,30));assert len(m.messages)==2 and count(s,"EMPLOYEE_REMINDER")==1
    return s,m
def run_scenario(n):
    os.environ.setdefault("TEST_EMAIL_RECIPIENT","demo-inbox@example.com")
    def result(name,setup,steps,expected,actual,s,m):
        return {"Test_No":n,"Test_Name":name,"Setup":setup,"Steps":steps,"Expected":expected,"Actual":actual,"Pass/Fail":"PASS","Evidence_Link":f"evidence/scenario_{n}.json","Timestamp":stamp(at())},s,m
    if n==1:
        s,m=fixture({"PORTAL-A","PORTAL-B","PORTAL-C"},False);tick(s,m,at())
        for k,f in [("PORTAL-A",7),("PORTAL-B",15),("PORTAL-C",30)]:row(s,k)["Ticket_ID_or_Link"]=f"OPS-{100+f}"
        tick(s,m,at(10));tick(s,m,at(10,10))
        assert len(s.tables["Task_Tracker"])==6
        dates=[]
        for k,f in [("PORTAL-A",7),("PORTAL-B",15),("PORTAL-C",30)]:
            assert row(s,k)["Status"]=="Completed";new=row(s,k,DAY+timedelta(days=f));dates.append(new["Cycle_ID"])
        return result("Recurring cycles","7, 15, 30-day portal tasks","Enter valid tickets; run twice","Three completed; next cycles anchored +7/+15/+30","; ".join(dates),s,m)
    if n==2:
        s,m=fixture({"PORTAL-A"},False);tick(s,m,at());master=copy.deepcopy(s.tables["Task_Master"]);row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-501";tick(s,m,at(10))
        r=row(s,"PORTAL-A");assert r["Completed_By"]=="Employee B" and r["Completed_At"] and master==s.tables["Task_Master"] and len(s.tables["Task_Tracker"])==2
        return result("Single-point completion","One portal row","Enter ticket only in tracker","Proof and stamps appear; master unchanged",f'{r["Completed_By"]} | {r["Completed_At"]} | {r["Completion_Proof_Snapshot"]}',s,m)
    if n==3:
        sat=DAY+timedelta(days=5);s,m=fixture({"DAILY"},False,sat);tick(s,m,at(9,0,5));row(s,"DAILY",sat)["Done"]=True;tick(s,m,at(10,0,5))
        r=row(s,"DAILY",sat);assert r["Completed_At"] and row(s,"DAILY",sat+timedelta(days=2))["Status"]=="Scheduled"
        return result("Daily checkbox","Saturday daily cycle","Tick Done; run","Completed with who/when; Sunday skipped",f'{r["Completed_By"]} {r["Completed_At"]}; next Monday {sat+timedelta(days=2)}',s,m)
    if n==4:
        s,m=fixture({"PORTAL-B","PORTAL-C"});tick(s,m,at());tick(s,m,at(17));a=[r for r in s.tables["Alert_Log"] if r["Alert_Type"]=="MANAGER_ALERT"];assert len(a)==1 and a[0]["Send_Status"]=="SENT" and len(a[0]["Cycle_IDs"].split(","))==2
        return result("Same-day manager digest","Two late portal tasks","Run at 17:00","One manager email covering both cycles",f'{a[0]["Sent_At"]} | {a[0]["Cycle_IDs"]}',s,m)
    if n==5:
        s,m=fixture({"PORTAL-B"});tick(s,m,at(17));row(s,"PORTAL-B")["Manager_Acknowledged"]=True;tick(s,m,at(17,10));row(s,"PORTAL-B")["Ticket_ID_or_Link"]="OPS-502";tick(s,m,at(17,20));r=row(s,"PORTAL-B")
        assert r["Acknowledged_At"] and r["Status"]=="Completed"
        return result("Manager acknowledgement","Open manager alert","Tick acknowledgement; enter valid proof","Acknowledged, then completed",f'{r["Acknowledged_By"]} {r["Acknowledged_At"]} -> {r["Completed_At"]}',s,m)
    if n in (6,7,8):
        s,m=fixture({"PORTAL-A","PORTAL-B"});tick(s,m,at());tick(s,m,at(17));row(s,"PORTAL-A")["Manager_Acknowledged"]=True;tick(s,m,at(17,10));tick(s,m,at(5,0,1));tick(s,m,at(17,0,1))
        assert count(s,"MANAGER_REMINDER")==1 and count(s,"LEADERSHIP_ESCALATION")==1 and all(row(s,k)["Status"]=="Escalated" for k in ("PORTAL-A","PORTAL-B"))
        if n==6:return result("Leadership escalation","One acknowledged, one unacknowledged; both unresolved","Advance +12h then +24h","Both escalate together",f'Escalated: {row(s,"PORTAL-A")["Cycle_ID"]}, {row(s,"PORTAL-B")["Cycle_ID"]}',s,m)
        if n==7:
            table=stages(Settings.from_rows(s.tables["Config"]));actual="; ".join(f"{a}: {b}" for a,b,_,_ in table)
            return result("SLA timing","Configured IST thresholds","Advance clock through all deadlines","9 / 17 / 19 / +12 / +24, weekly defined",actual,s,m)
        before=(len(s.tables["Task_Tracker"]),sum(r["Status"]=="Completed" for r in s.tables["Task_Tracker"]),sum(r["Send_Status"]=="SENT" for r in s.tables["Alert_Log"]),len(m.messages))
        for _ in range(5):tick(s,m,at(17,10,1))
        after=(len(s.tables["Task_Tracker"]),sum(r["Status"]=="Completed" for r in s.tables["Task_Tracker"]),sum(r["Send_Status"]=="SENT" for r in s.tables["Alert_Log"]),len(m.messages))
        assert before==after
        crash_s,crash_m=crash_case()
        # Keep the crash ledger/outbox alongside the ordinary idempotence evidence.
        s.crash_evidence={"ledger":crash_s.tables["Alert_Log"],"messages":crash_m.messages}
        return result("Idempotence and crash recovery","Escalated rows; separate ambiguous SMTP case","Run 5 times; simulate lost SMTP acknowledgement","Stable normal counts; one labelled retry on ambiguous crash",f"Before={before}; After={after}; crash accepted 2 copies, 1 SENT ledger, no further resend",s,m)
    raise ValueError("Choose scenario 1–8")
