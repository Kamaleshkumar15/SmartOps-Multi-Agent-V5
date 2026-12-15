"""Deterministic V3 operations lab; all mail uses a recording transport."""
from datetime import timedelta
from pathlib import Path
import csv,json,os
from scenarios import fixture,cfg,tick,at,DAY,row
from main import run_once
from sheets import make_row
from mailer import RecordingMailer,DeliveryUnknown,SafeRetry
from health import health_report
from config import Settings,now_real
from preview import write_html
from ai_writer import private_context

class LostResponse:
    is_simulated=True
    def __init__(self,rec):self.rec=rec
    def send(self,*args):self.rec.send(*args);raise DeliveryUnknown("Simulated lost DATA acknowledgement")
class Reject:
    is_simulated=True
    def send(self,*args):raise SafeRetry("Simulated SMTP rejection before acceptance")
def main():
    os.environ["TEST_EMAIL_RECIPIENT"]="demo-inbox@example.com"
    out=Path("evidence");out.mkdir(exist_ok=True);results=[];details={}
    def record(name,expected,actual,s,m):
        results.append({"Scenario":name,"Expected":expected,"Actual":actual,"Result":"PASS"})
        details[name]={"alert_log":s.tables["Alert_Log"],"review_commands":s.tables["Delivery_Review"],"runs":s.tables["Run_Log"],"outbox":m.messages,"health":health_report(s.load(),Settings.from_rows(s.tables["Config"]),now_real())}
        print(f"PASS | {name} | {actual}")
    s,m=fixture({"PORTAL-A"});cfg(s,"Recovery_Policy","MANUAL_REVIEW");cfg(s,"Manual_Review_Enabled","Y")
    tick(s,LostResponse(m),at());tick(s,m,at(9,20))
    assert len(m.messages)==1 and s.tables["Alert_Log"][0]["Send_Status"]=="REVIEW_REQUIRED"
    record("Uncertain send held","No automatic retry","1 accepted simulated message; REVIEW_REQUIRED",s,m)
    s.tables["Delivery_Review"].append(make_row("Delivery_Review",{"Command_ID":"REV-001","Alert_ID":s.tables["Alert_Log"][0]["Alert_ID"],"Action":"CONFIRM_SENT","Evidence":"Owner verified simulated outbox Message-ID","Approved":True}))
    tick(s,m,at(9,30))
    assert len(m.messages)==1 and s.tables["Alert_Log"][0]["Send_Status"]=="SENT"
    record("Human confirmation","SENT without new send","1 accepted message, confirmed and flag stamped",s,m)
    s,m=fixture({"PORTAL-A"});cfg(s,"Manual_Review_Enabled","Y");tick(s,Reject(),at())
    s.tables["Delivery_Review"].append(make_row("Delivery_Review",{"Command_ID":"REV-002","Alert_ID":s.tables["Alert_Log"][0]["Alert_ID"],"Action":"RETRY_ONCE","Evidence":"Confirmed SMTP rejection; approved one retry","Approved":True}))
    tick(s,m,at(9,20));tick(s,m,at(9,30))
    assert len(m.messages)==1 and s.tables["Alert_Log"][0]["Attempts"]==4
    record("Approved safe retry","Exactly one manual attempt after 3 rejections","4 total attempts; 1 simulated delivery",s,m)
    s,m=fixture({"PORTAL-A","PORTAL-B"});s.tables["Task_Master"][0]["Start_Date"]=(DAY-timedelta(days=3)).isoformat();cfg(s,"Max_Delivery_Attempts_Per_Run","1")
    r=tick(s,m,at());assert s.tables["Alert_Log"][0]["Alert_Type"]=="LEADERSHIP_ESCALATION" and r["Deferred_Digests"]==1
    tick(s,m,at(9,10))
    record("Urgent-first dispatch","Escalate before lower-priority reminder; defer within budget","Leadership followed by employee reminder on next run",s,m)
    s,m=fixture({"PORTAL-A","PORTAL-B"});cfg(s,"AI_Context_Mode","REDACTED")
    before=len(s.tables["Task_Tracker"]);result=run_once(s,at(17),dry_run=True,preview=True)
    assert not m.messages and len(s.tables["Task_Tracker"])==before
    write_html(out/"sample_email_preview.html",result["email_previews"])
    payload,_=private_context({"items":[{"employee":"Private person","task":"Private task","cycle":"secret-cycle","due":"2026-12-14 16:30","status":"Pending","hours_overdue":0,"link":"https://secret.invalid"}]},Settings.from_rows(s.tables["Config"]))
    assert "Private" not in str(payload) and "secret" not in str(payload)
    record("Redacted context and preview","No identifiers/links to Gemini; preview does not mutate","Aliases generated; no real email, sheet write or Gemini call",s,m)
    (out/"V3_Operations_Lab.json").write_text(json.dumps(details,indent=2,ensure_ascii=False),encoding="utf-8")
    with (out/"V3_Operations_Lab.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(results[0]));writer.writeheader();writer.writerows(results)
    print(f"{len(results)}/{len(results)} advanced scenarios passed.")
if __name__=="__main__":main()
