"""Regression suite using unittest classes collected by pytest."""
import unittest,os,copy
from unittest.mock import patch,MagicMock
from datetime import date,timedelta
from scenarios import fixture,cfg,tick,row,at,DAY,count,run_scenario,crash_case
from main import run_once
from config import Settings,stamp,now_real
from models import Task,Cycle
from cycles import generate_cycles
from sla import action,weekly_due
from ai_writer import write_email
from mailer import SafeRetry,RecordingMailer,DeliveryUnknown
from sheets import MemorySheet,GoogleSheet,cell
from setup_sheet import NAMES,build_requests
from schema import SCHEMAS
from locks import Lease
class Tests(unittest.TestCase):
    def setUp(self):
        p=patch.dict(os.environ,{"TEST_EMAIL_RECIPIENT":"test@example.com","GEMINI_API_KEY":""});p.start();self.addCleanup(p.stop)
    def test_all_assignment_scenarios(self):
        for n in range(1,9):
            with self.subTest(n=n):self.assertEqual(run_scenario(n)[0]["Pass/Fail"],"PASS")
    def test_holiday_skip(self):
        saturday=DAY+timedelta(days=5);s,m=fixture({"DAILY"},False,saturday);cfg(s,"Holidays","2026-12-21")
        tick(s,m,at(9,0,5));row(s,"DAILY",saturday)["Done"]=True;tick(s,m,at(10,0,5));self.assertTrue(row(s,"DAILY",date(2026,12,22)))
    def test_month_end_30_days(self):
        d=date(2026,12,31);s,m=fixture({"PORTAL-C"},False,d);tick(s,m,at(9,0,17));row(s,"PORTAL-C",d)["Ticket_ID_or_Link"]="OPS-123";tick(s,m,at(10,0,17));self.assertTrue(row(s,"PORTAL-C",date(2027,1,30)))
    def test_cadence_late_completion(self):
        s,m=fixture({"PORTAL-A"},False);tick(s,m,at());row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-123";tick(s,m,at(12,0,2));self.assertTrue(row(s,"PORTAL-A",DAY+timedelta(days=7)));self.assertEqual(row(s,"PORTAL-A")["Days_Late"],2)
    def test_no_catchup_flood(self):
        s,m=fixture({"PORTAL-A"},False);r=tick(s,m,at(9,0,22));self.assertEqual(len(s.tables["Task_Tracker"]),1);self.assertEqual(s.tables["Task_Tracker"][0]["Cycle_Due_Date"],"2027-01-04");self.assertTrue(r["skipped"])
    def test_invalid_ticket(self):
        s,m=fixture({"PORTAL-A"},False);tick(s,m,at());row(s,"PORTAL-A")["Ticket_ID_or_Link"]="no ticket";tick(s,m,at(12));self.assertEqual(row(s,"PORTAL-A")["Proof_Valid"],"N");self.assertFalse(row(s,"PORTAL-A")["Completed_At"])
    def test_per_task_regex(self):
        s,m=fixture({"PORTAL-A"},False);s.tables["Task_Master"][0]["Ticket_Regex"]=r"^A\d{2}$";tick(s,m,at());row(s,"PORTAL-A")["Ticket_ID_or_Link"]="A12";tick(s,m,at(10));self.assertEqual(row(s,"PORTAL-A")["Status"],"Completed")
    def test_duplicate_ticket_reject(self):
        s,m=fixture({"PORTAL-A"},False);cfg(s,"Duplicate_Ticket_Policy","REJECT");tick(s,m,at());row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-123";tick(s,m,at(10));d=DAY+timedelta(days=7);row(s,"PORTAL-A",d)["Ticket_ID_or_Link"]="OPS-123";tick(s,m,at(12,0,7));self.assertEqual(row(s,"PORTAL-A",d)["Proof_Valid"],"N")
    def test_duplicate_ticket_warn(self):
        s,m=fixture({"PORTAL-A"},False);tick(s,m,at());row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-123";tick(s,m,at(10));d=DAY+timedelta(days=7);row(s,"PORTAL-A",d)["Ticket_ID_or_Link"]="OPS-123";tick(s,m,at(12,0,7));self.assertEqual(row(s,"PORTAL-A",d)["Proof_Valid"],"WARN");self.assertEqual(row(s,"PORTAL-A",d)["Status"],"Completed")
    def test_double_completion_immutable(self):
        s,m=fixture({"PORTAL-A"},False);tick(s,m,at());row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-123";tick(s,m,at(17));old=copy.deepcopy(row(s,"PORTAL-A"));row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-999";tick(s,m,at(18));self.assertEqual(row(s,"PORTAL-A")["Completed_At"],old["Completed_At"]);self.assertEqual(row(s,"PORTAL-A")["Completion_Proof_Snapshot"],"OPS-123");self.assertEqual(row(s,"PORTAL-A")["On_Time"],"N")
    def test_strict_daily(self):
        s,m=fixture({"DAILY"},False);cfg(s,"Require_Daily_Drive_Link","Y");tick(s,m,at());row(s,"DAILY")["Done"]=True;tick(s,m,at(10));self.assertEqual(row(s,"DAILY")["Proof_Valid"],"N");row(s,"DAILY")["Remarks"]="https://drive.google.com/file/d/demo/view";tick(s,m,at(11));self.assertEqual(row(s,"DAILY")["Status"],"Completed")
    def test_weekend_alert_roll(self):
        sunday=DAY+timedelta(days=6);s,m=fixture({"PORTAL-A"},True,sunday);tick(s,m,at(19,0,6));self.assertEqual(len(m.messages),0);tick(s,m,at(9,0,7));self.assertEqual(count(s,"MANAGER_ALERT"),1)
    def test_roll_portal_optional(self):
        sunday=DAY+timedelta(days=6);s,m=fixture({"PORTAL-A"},False,sunday);cfg(s,"Roll_Portal_Due_Date","Y");tick(s,m,at(9,0,6));r=row(s,"PORTAL-A",sunday+timedelta(days=1));self.assertEqual(r["Cadence_Date"],sunday.isoformat())
    def test_highest_late_start(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(18,0,1));self.assertEqual([r["Alert_Type"] for r in s.tables["Alert_Log"]],["LEADERSHIP_ESCALATION"])
    def test_daily_19_cutoff(self):
        s,m=fixture({"DAILY"});tick(s,m,at(17));self.assertEqual(count(s,"MANAGER_ALERT"),0);tick(s,m,at(19));self.assertEqual(count(s,"MANAGER_ALERT"),1)
    def test_completed_without_ack_no_escalation(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(17));row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-321";tick(s,m,at(18));tick(s,m,at(18,0,1));self.assertEqual(count(s,"LEADERSHIP_ESCALATION"),0);self.assertFalse(row(s,"PORTAL-A")["Acknowledged_At"])
    def test_ack_but_unresolved(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(17));row(s,"PORTAL-A")["Manager_Acknowledged"]=True;tick(s,m,at(17,10));tick(s,m,at(5,0,1));self.assertEqual(count(s,"MANAGER_REMINDER"),0);tick(s,m,at(17,0,1));self.assertEqual(count(s,"LEADERSHIP_ESCALATION"),1)
    def test_weekly_digest_once(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(17));tick(s,m,at(17,0,1));tick(s,m,at(9,0,7));tick(s,m,at(9,10,7));self.assertEqual(count(s,"WEEKLY_DIGEST"),1)
    def test_dry_run_is_readonly(self):
        s,m=fixture({"PORTAL-A"});before=copy.deepcopy(s.tables);r=run_once(s,at(17),m,True);self.assertEqual(s.tables,before);self.assertEqual(len(m.messages),0);self.assertEqual(r["plans"][0]["kind"],"MANAGER_ALERT")
    def test_email_disabled(self):
        s,m=fixture(enabled=False);tick(s,m,at(19));self.assertFalse(s.tables["Alert_Log"]);self.assertFalse(m.messages)
    def test_fallback_validation(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"AI_Enabled","Y");c=Settings.from_rows(s.tables["Config"])
        data={"items":[{"employee":"Employee B","task":"Portal Task A","cycle":"PORTAL-A|2026-12-14","due":"2026-12-14 16:30","status":"Pending","hours_overdue":0,"link":"https://example.invalid"}]}
        with patch.dict(os.environ,{"GEMINI_API_KEY":"not-real"}):
            result=write_email("employee_reminder",data,c,request=lambda *a:{"subject":"S","body":"Invented"});self.assertEqual(result["generated_by"],"TEMPLATE")
            result=write_email("employee_reminder",data,c,request=lambda *a:{"subject":"Tasks","body":"Employee B: Portal Task A"});self.assertEqual(result["generated_by"],"AI");self.assertIn("PORTAL-A|2026-12-14",result["body_html"])
    def test_retry_exhausted(self):
        class Fail:
            def send(self,*a):raise SafeRetry("RCPT rejected")
        s,m=fixture({"PORTAL-A"});r=tick(s,Fail(),at());a=s.tables["Alert_Log"][0];self.assertEqual(a["Attempts"],3);self.assertEqual(a["Send_Status"],"FAILED");self.assertFalse(row(s,"PORTAL-A")["Employee_Reminder_Sent_At"]);self.assertTrue(r["errors"])
    def test_pending_crash_recovery(self):
        s,m=crash_case();self.assertEqual(len(m.messages),2);self.assertEqual(s.tables["Alert_Log"][0]["Recovery_Count"],1)
    def test_lease_active_and_expired(self):
        s,m=fixture();s.write_lock({"Owner":"old","Acquired_At":stamp(now_real()),"Expires_At":stamp(now_real()+timedelta(minutes=5))})
        with self.assertRaises(RuntimeError):
            with Lease(s,8):pass
        s.write_lock({"Owner":"old","Acquired_At":stamp(now_real()-timedelta(minutes=9)),"Expires_At":stamp(now_real()-timedelta(minutes=1))})
        with Lease(s,8) as lease:self.assertTrue(lease.events)
        self.assertFalse(s.read_lock()["Owner"])
    def test_chunk_limit(self):
        s,m=fixture({"PORTAL-A","PORTAL-B","PORTAL-C"});cfg(s,"Max_Items_Per_Email","2");tick(s,m,at(17));self.assertEqual(count(s,"MANAGER_ALERT"),2)
    def test_header_reorder_atomic_commit(self):
        book=MagicMock();ws=[]
        for i,n in enumerate(SCHEMAS):
            w=MagicMock();w.title=n;w.id=i;w.row_count=2000;ws.append(w)
        book.worksheets.return_value=ws;repo=GoogleSheet(book)
        repo.headers={n:list(reversed(h)) for n,h in SCHEMAS.items()}
        s,m=fixture({"PORTAL-A"},False);tick(s,m,at());snap=s.load();snap.rows("Task_Tracker")[0]["Validation_Message"]="test"
        snap.append("Alert_Log",{"Alert_ID":"z"});repo.commit(snap)
        args=book.batch_update.call_args[0][0]["requests"];self.assertEqual(args[0]["updateCells"]["start"]["columnIndex"],repo.headers["Task_Tracker"].index("Validation_Message"));self.assertEqual(len(args),2)
    def test_setup_contract(self):
        ids={n:i+1 for i,n in enumerate(NAMES)};req=build_requests(ids,"bot@example.com",DAY,["manager@example.com"])
        self.assertEqual(len(NAMES),12);self.assertEqual(sum("addFilterView" in r for r in req),4);self.assertIn("COUNTIFS",str(req));self.assertIn("My_Tasks",str(ids));self.assertIn("Managers only",str(req))
    def test_inputs_never_overwritten(self):
        s,m=fixture({"PORTAL-A"},False);tick(s,m,at());snap=s.load();snap.rows("Task_Tracker")[0]["Done"]=True
        with self.assertRaises(ValueError):list(snap.changes())
    def test_raw_cell(self):self.assertEqual(cell("=1+1")["userEnteredValue"],{"stringValue":"=1+1"})
if __name__=="__main__":unittest.main()
