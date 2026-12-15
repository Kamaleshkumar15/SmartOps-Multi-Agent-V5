"""V3 safety, owner review, health, privacy and throttling tests."""
import copy,os,unittest,tempfile
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch
from scenarios import fixture,cfg,tick,row,at,DAY
from main import run_once
from config import Settings,stamp,now_real
from sheets import make_row
from mailer import SafeRetry,DeliveryUnknown,RecordingMailer
from ai_writer import write_email
from health import health_report
from doctor import inspect
from preview import write_html
from setup_sheet import NAMES,build_requests
class SafeFailure:
    is_simulated=True
    def send(self,*args):raise SafeRetry("Server explicitly rejected")
class Ambiguous:
    is_simulated=True
    def __init__(self,rec):self.rec=rec
    def send(self,*args):self.rec.send(*args);raise DeliveryUnknown("Lost SMTP acknowledgement")
def command(sheet,action="CONFIRM_SENT",id="REV-001",approved=True,evidence="Reviewed test inbox and matching Message-ID"):
    r=make_row("Delivery_Review",{"Command_ID":id,"Alert_ID":sheet.tables["Alert_Log"][0]["Alert_ID"],"Action":action,"Evidence":evidence,"Approved":approved})
    sheet.tables["Delivery_Review"].append(r);return r
class V3(unittest.TestCase):
    def setUp(self):
        p=patch.dict(os.environ,{"TEST_EMAIL_RECIPIENT":"test@example.com","GEMINI_API_KEY":""});p.start();self.addCleanup(p.stop)
    def hold(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"Recovery_Policy","MANUAL_REVIEW");cfg(s,"Manual_Review_Enabled","Y");tick(s,Ambiguous(m),at())
        self.assertEqual(s.tables["Alert_Log"][0]["Send_Status"],"REVIEW_REQUIRED");return s,m
    def test_manual_hold_no_resend(self):
        s,m=self.hold()
        for i in range(5):tick(s,m,at(9,20+i))
        self.assertEqual(len(m.messages),1)
    def test_confirm_sent_without_resend(self):
        s,m=self.hold();command(s);r=tick(s,m,at(9,20))
        self.assertEqual(len(m.messages),1);self.assertEqual(r["Reviews_Applied"],1)
        self.assertEqual(s.tables["Alert_Log"][0]["Send_Status"],"SENT");self.assertEqual(row(s,"PORTAL-A")["Employee_Reminder_Sent_At"],stamp(at()))
        tick(s,m,at(9,30));self.assertEqual(len(m.messages),1)
    def test_owner_review_disabled(self):
        s,m=self.hold();cfg(s,"Manual_Review_Enabled","N");command(s);tick(s,m,at(9,20));self.assertFalse(s.tables["Delivery_Review"][0]["Result"]);self.assertEqual(len(m.messages),1)
    def test_evidence_and_approval(self):
        s,m=self.hold();command(s,id="REV-001",approved=False);command(s,id="REV-002",evidence="x");tick(s,m,at(9,20))
        self.assertFalse(s.tables["Delivery_Review"][0]["Result"]);self.assertEqual(s.tables["Delivery_Review"][1]["Result"],"REJECTED");self.assertEqual(s.tables["Alert_Log"][0]["Send_Status"],"REVIEW_REQUIRED")
    def test_duplicate_review_commands(self):
        s,m=self.hold();command(s);command(s);tick(s,m,at(9,20))
        self.assertEqual([r["Result"] for r in s.tables["Delivery_Review"]],["REJECTED","REJECTED"])
    def test_confirm_never_reopens_completed(self):
        s,m=self.hold();row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-123";command(s);tick(s,m,at(9,20))
        self.assertEqual(row(s,"PORTAL-A")["Status"],"Completed");self.assertEqual(len(m.messages),1)
    def test_manual_retry_one_extra(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"Manual_Review_Enabled","Y");tick(s,SafeFailure(),at())
        command(s,"RETRY_ONCE",evidence="Checked inbox; transport explicitly rejected original attempts");tick(s,m,at(9,20))
        a=s.tables["Alert_Log"][0];self.assertEqual(a["Attempts"],4);self.assertTrue(a["Manual_Retry_Used"]);self.assertTrue(m.messages[-1]["subject"].endswith("(review retry)"))
        command(s,"RETRY_ONCE","REV-002");tick(s,m,at(9,30));self.assertEqual(len(m.messages),1);self.assertEqual(s.tables["Delivery_Review"][1]["Result"],"REJECTED")
    def test_manual_retry_does_not_send_stale(self):
        s,m=self.hold();row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-555";command(s,"RETRY_ONCE");tick(s,m,at(9,20))
        self.assertEqual(len(m.messages),1);self.assertEqual(s.tables["Alert_Log"][0]["Send_Status"],"REVIEW_REQUIRED")
    def test_cancel_review(self):
        s,m=self.hold();command(s,"CANCEL");tick(s,m,at(9,20));self.assertEqual(s.tables["Alert_Log"][0]["Send_Status"],"CANCELLED");self.assertEqual(len(m.messages),1)
    def test_budget_prioritizes_escalation(self):
        s,m=fixture({"PORTAL-A","PORTAL-B"});s.tables["Task_Master"][0]["Start_Date"]=(DAY-timedelta(days=3)).isoformat();cfg(s,"Max_Delivery_Attempts_Per_Run","1")
        a=tick(s,m,at());self.assertEqual(s.tables["Alert_Log"][0]["Alert_Type"],"LEADERSHIP_ESCALATION");self.assertEqual(a["Delivery_Attempts"],1);self.assertEqual(a["Deferred_Digests"],1)
        tick(s,m,at(9,10));self.assertEqual(s.tables["Alert_Log"][1]["Alert_Type"],"EMPLOYEE_REMINDER")
    def test_soft_run_deadline_defers_without_reservation(self):
        s,m=fixture({"PORTAL-A"})
        with patch("alerts.monotonic",return_value=10**18):r=tick(s,m,at())
        self.assertEqual(r["Deferred_Digests"],1);self.assertFalse(m.messages);self.assertFalse(s.tables["Alert_Log"])
    def test_safe_failure_budget_resume(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"Max_Delivery_Attempts_Per_Run","1");tick(s,SafeFailure(),at())
        self.assertEqual(s.tables["Alert_Log"][0]["Send_Status"],"RETRY_READY");tick(s,m,at(9,10));self.assertEqual(s.tables["Alert_Log"][0]["Attempts"],2);self.assertEqual(len(m.messages),1)
    def test_routing_change_blocks_old_reservation(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"Max_Delivery_Attempts_Per_Run","1");tick(s,SafeFailure(),at());s.tables["Task_Master"][0]["Employee_Email"]="changed@example.com"
        tick(s,m,at(9,10));self.assertEqual(len(m.messages),0);self.assertEqual(s.tables["Alert_Log"][0]["Send_Status"],"CANCELLED")
    def test_domain_allowlist_live(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"Test_Mode","N");cfg(s,"Allowed_Recipient_Domains","company.com")
        c=Settings.from_rows(s.tables["Config"])
        with patch.dict(os.environ,{"ALLOW_LIVE_EMAIL":"Y"}):
            self.assertEqual(c.recipient("employee@company.com"),"employee@company.com")
            with self.assertRaises(ValueError):c.recipient("employee@evilcompany.com")
    def test_production_test_history_rejected(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at());cfg(s,"Test_Mode","N");cfg(s,"Test_Now_Override","")
        with self.assertRaises(ValueError):run_once(s,at(9,20))
    def test_duplicate_membership_fails_closed(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at());dup=copy.deepcopy(s.tables["Alert_Log"][0]);dup.update(Alert_ID="duplicate",Dedup_Key="another-key");s.tables["Alert_Log"].append(dup)
        with self.assertRaises(ValueError):tick(s,m,at(9,20))
    def test_redacted_ai_never_gets_links_or_names(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"AI_Enabled","Y");cfg(s,"AI_Context_Mode","REDACTED");c=Settings.from_rows(s.tables["Config"])
        context={"items":[{"employee":"Secret Employee","task":"Secret Task","cycle":"secret-id","due":"2026-12-14 16:30","status":"Pending","hours_overdue":0,"link":"https://secret.invalid/sheet"}]}
        def fake(kind,payload,cfg):
            self.assertNotIn("secret",str(payload).lower());return {"subject":"Reminder","body":"PERSON_001: TASK_001"}
        with patch.dict(os.environ,{"GEMINI_API_KEY":"dummy"}):
            result=write_email("employee_reminder",context,c,fake)
        self.assertEqual(result["generated_by"],"AI");self.assertIn("Secret Employee: Secret Task",result["body_text"]);self.assertIn("https://secret.invalid/sheet",result["body_text"])
    def test_preview_read_only_and_no_ai(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"AI_Enabled","Y");before=copy.deepcopy(s.tables);r=run_once(s,at(),dry_run=True,preview=True)
        self.assertEqual(before,s.tables);self.assertEqual(r["email_previews"][0]["generated_by"],"TEMPLATE")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"preview.html";write_html(p,r["email_previews"]);self.assertIn("No email sent",p.read_text())
    def test_health_reports_attention(self):
        s,m=self.hold();report=health_report(s.load(),Settings.from_rows(s.tables["Config"]),now_real());self.assertEqual(report["health"],"ATTENTION");self.assertEqual(report["needs_review"],1)
    def test_doctor_does_not_mutate(self):
        s,m=fixture({"PORTAL-A"},False);before=copy.deepcopy(s.tables);report=inspect(s);self.assertTrue(report["ready"]);self.assertEqual(s.tables,before)
    def test_review_inputs_protected_by_engine(self):
        s,m=self.hold();command(s);snap=s.load();snap.rows("Delivery_Review")[0]["Evidence"]="Changed"
        with self.assertRaises(ValueError):list(snap.changes())
    def test_dashboard_setup_contract(self):
        ids={n:i+1 for i,n in enumerate(NAMES)};req=build_requests(ids,"bot@example.com",DAY)
        self.assertEqual(len(ids),12);self.assertIn("Heartbeat age",str(req));self.assertIn("Owner-only delivery",str(req));self.assertIn("RETRY_ONCE",str(req))
if __name__=="__main__":unittest.main()
