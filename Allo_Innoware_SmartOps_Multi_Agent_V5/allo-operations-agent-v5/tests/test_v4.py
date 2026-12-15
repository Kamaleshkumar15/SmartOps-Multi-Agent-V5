"""Regression tests for operational intelligence, durable offline simulator and HTTP guards."""
import copy
from datetime import timedelta
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
import unittest

from config import Settings, stamp
from scenarios import fixture, cfg, tick, row, at
from insights import build_report, build_tasks, reconcile
from reporting import export, spreadsheet_safe, report_html
from simulator import SandboxStore, Conflict
from dashboard import handler_for
from doctor import inspect
from main import run_once

def report(s, now):
    snap=s.load()
    return build_report(snap,Settings.from_rows(snap.rows("Config")),now)

def find(r, key):
    return next(x for x in r["open_cycles"] if x["cycle_id"].startswith(key+"|"))

class V4Tests(unittest.TestCase):
    def setUp(self):
        patcher=patch.dict(os.environ,{"TEST_EMAIL_RECIPIENT":"test@example.com","GEMINI_API_KEY":"this-must-not-be-used"})
        patcher.start()
        self.addCleanup(patcher.stop)
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp_path=Path(folder.name)

    def test_forecast_matches_actual_reminder(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(8,50))
        r=find(report(s,at(8,50)),"PORTAL-A")
        assert r["next_alert"]=={"kind":"EMPLOYEE_REMINDER","at":stamp(at()),"state":"UPCOMING"}
        plans=run_once(s,at(),dry_run=True)["plans"]
        assert plans[0]["kind"]==r["next_alert"]["kind"]

    def test_forecast_manager_and_daily_cutoffs(self):
        s,m=fixture({"PORTAL-A","DAILY"});tick(s,m,at())
        r=report(s,at(10))
        assert find(r,"PORTAL-A")["next_alert"]["at"]==stamp(at(17))
        assert find(r,"DAILY")["next_alert"]["at"]==stamp(at(19))

    def test_forecast_manager_nudge_then_escalation(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(17))
        r=find(report(s,at(17,10)),"PORTAL-A")
        assert r["next_alert"]["kind"]=="MANAGER_REMINDER"
        assert r["next_alert"]["at"]==stamp(at(5,d=1))
        row(s,"PORTAL-A")["Manager_Acknowledged"]=True;tick(s,m,at(17,10))
        r=find(report(s,at(17,10)),"PORTAL-A")
        assert r["next_alert"]["kind"]=="LEADERSHIP_ESCALATION"
        assert r["next_alert"]["at"]==stamp(at(17,d=1))

    def test_forecast_non_working_day_roll(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"Holidays","2026-12-15");tick(s,m,at(17))
        next_stage=find(report(s,at(18)),"PORTAL-A")["next_alert"]
        assert next_stage["at"]==stamp(at(9,d=2))

    def test_forecast_email_disabled(self):
        s,m=fixture({"PORTAL-A"},False);tick(s,m,at())
        assert find(report(s,at()),"PORTAL-A")["next_alert"]["state"]=="EMAIL_DISABLED"

    def test_forecast_respects_inactive(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(8,50))
        s.tables["Task_Master"][0]["Active"]="N"
        assert find(report(s,at()),"PORTAL-A")["next_alert"]["state"]=="INACTIVE"

    def test_report_does_not_mutate_or_send(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(8,50))
        before=copy.deepcopy(s.tables)
        with patch("mailer.GmailMailer.send",side_effect=AssertionError),patch("ai_writer.gemini",side_effect=AssertionError):
            r=report(s,at(17))
        assert s.tables==before and not m.messages and r["summary"]["overdue"]==1

    def test_performance_and_completion_delay(self):
        s,m=fixture({"PORTAL-A","PORTAL-B"});tick(s,m,at())
        row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-101";tick(s,m,at(10))
        row(s,"PORTAL-B")["Ticket_ID_or_Link"]="OPS-102";tick(s,m,at(17,30))
        r=report(s,at(17,30))
        assert r["summary"]["completed"]==2
        assert r["summary"]["on_time_pct"]==50
        assert r["summary"]["avg_completion_delay_hours"]==0.5
        assert r["summary"]["scheduled"]==2

    def test_reconcile_missing_flag_and_doctor_blocks(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at())
        row(s,"PORTAL-A")["Employee_Reminder_Sent_At"]=""
        r=report(s,at())
        assert any(f["code"]=="MISSING_FLAG" for f in r["findings"])
        diag=inspect(s)
        assert not diag["ready"] and diag["reconciliation_counts"]["ERROR"]==1

    def test_reconcile_changed_proof_and_assignment(self):
        s,m=fixture({"PORTAL-A","PORTAL-B"});tick(s,m,at())
        row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-101";tick(s,m,at(10))
        row(s,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-202"
        s.tables["Task_Master"][1]["Employee_Name"]="Another person"
        found={r["code"] for r in report(s,at(10))["findings"]}
        assert {"PROOF_CHANGED_AFTER_COMPLETION","ASSIGNMENT_CHANGED"}<=found

    def test_reconcile_unmatched_flag(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(8,50))
        row(s,"PORTAL-A")["Employee_Reminder_Sent_At"]=stamp(at())
        assert any(f["code"]=="FLAG_WITHOUT_LEDGER" for f in report(s,at())["findings"])

    def test_reconcile_normal_run_clean(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at());tick(s,m,at(17))
        assert not report(s,at(17))["findings"]

    def test_export_safe_csv_and_html(self):
        tmp_path=self.tmp_path
        s,m=fixture({"PORTAL-A"});tick(s,m,at(8,50))
        row(s,"PORTAL-A")["Employee"]='=HYPERLINK("evil")'
        row(s,"PORTAL-A")["Task_Name"]="<script>alert(1)</script>"
        r=report(s,at());export(r,tmp_path)
        assert len(list(tmp_path.iterdir()))==5
        assert "'=HYPERLINK" in (tmp_path/"priority_queue.csv").read_text(encoding="utf-8-sig")
        html=(tmp_path/"report.html").read_text()
        assert "<script>" not in html and "&lt;script&gt;" in html
        assert "example.com" not in (tmp_path/"report.json").read_text()

    def test_csv_formula_escape_equal(self):
        assert spreadsheet_safe("=SUM(1,2)").startswith("'")

    def test_csv_formula_escape_plus(self):
        assert spreadsheet_safe("+1").startswith("'")

    def test_csv_formula_escape_minus(self):
        assert spreadsheet_safe("-2").startswith("'")

    def test_csv_formula_escape_at(self):
        assert spreadsheet_safe("@SUM(1)").startswith("'")

    def test_csv_formula_escape_spaced(self):
        assert spreadsheet_safe("  =1").startswith("'")

    def test_csv_formula_escape_tab(self):
        assert spreadsheet_safe("\ttext").startswith("'")

    def check_invalid_execution_budget(self,budget):
        s,m=fixture();cfg(s,"Run_Time_Budget_Seconds",budget)
        with self.assertRaises(ValueError):Settings.from_rows(s.tables["Config"])

    def test_config_invalid_execution_budget_zero(self):
        self.check_invalid_execution_budget("0")

    def test_config_invalid_execution_budget_large(self):
        self.check_invalid_execution_budget("361")

    def test_config_invalid_execution_budget_negative(self):
        self.check_invalid_execution_budget("-20")

    def test_config_budget_shorter_than_lease(self):
        s,m=fixture();cfg(s,"Lock_TTL_Minutes","1")
        with self.assertRaises(ValueError):Settings.from_rows(s.tables["Config"])

    def test_simulator_persists_revision_and_no_network(self):
        tmp_path=self.tmp_path
        db=tmp_path/"sandbox.sqlite3";s=SandboxStore(db);a=s.read()
        with patch("sheets.connect",side_effect=AssertionError),patch("mailer.GmailMailer.send",side_effect=AssertionError),patch("ai_writer.gemini",side_effect=AssertionError):
            b=s.mutate(a["revision"],{"action":"advance","minutes":10})
        assert len(b["outbox"])==4
        assert SandboxStore(db).read()["revision"]==b["revision"]
        assert len(SandboxStore(db).read()["outbox"])==4
        with self.assertRaises(Conflict):s.mutate(a["revision"],{"action":"run"})

    def test_simulator_bad_transition_rollback(self):
        tmp_path=self.tmp_path
        s=SandboxStore(tmp_path/"sandbox.sqlite3");a=s.read()
        with self.assertRaises(ValueError):s.mutate(a["revision"],{"action":"set_clock","clock":"2025-01-01T00:00"})
        assert s.read()==a

    def test_simulator_employee_completion_and_replay(self):
        tmp_path=self.tmp_path
        s=SandboxStore(tmp_path/"sandbox.sqlite3");a=s.read()
        cid=next(r["Cycle_ID"] for r in a["tasks"] if r["Proof_Required"]=="TICKET")
        a=s.mutate(a["revision"],{"action":"proof","cycle_id":cid,"proof":"bad"})
        assert next(r for r in a["tasks"] if r["Cycle_ID"]==cid)["Proof_Valid"]=="N"
        b=s.mutate(a["revision"],{"action":"proof","cycle_id":cid,"proof":"OPS-123"})
        assert next(r for r in b["tasks"] if r["Cycle_ID"]==cid)["Status"]=="Completed"
        count=len(b["tasks"])
        c=s.mutate(b["revision"],{"action":"run"})
        assert len(c["tasks"])==count and c["report"]["summary"]["completed"]==1

    def test_simulator_ack_and_escalation(self):
        tmp_path=self.tmp_path
        s=SandboxStore(tmp_path/"sandbox.sqlite3");a=s.read()
        b=s.mutate(a["revision"],{"action":"set_clock","clock":"2026-12-14T17:00"})
        cid=next(r["Cycle_ID"] for r in b["tasks"] if r["Cycle_ID"].startswith("PORTAL-A"))
        c=s.mutate(b["revision"],{"action":"ack","cycle_id":cid})
        assert next(r for r in c["tasks"] if r["Cycle_ID"]==cid)["Acknowledged_At"]
        d=s.mutate(c["revision"],{"action":"advance","minutes":1440})
        assert next(r for r in d["tasks"] if r["Cycle_ID"]==cid)["Status"]=="Escalated"

    def test_simulator_unknown_send_owner_confirmation(self):
        tmp_path=self.tmp_path
        s=SandboxStore(tmp_path/"sandbox.sqlite3");a=s.read()
        b=s.mutate(a["revision"],{"action":"fault","mode":"lost","minutes":10})
        alert=next(r for r in b["alerts"] if r["Send_Status"]=="REVIEW_REQUIRED")
        count=len(b["outbox"])
        c=s.mutate(b["revision"],{"action":"review","alert_id":alert["Alert_ID"],"decision":"CONFIRM_SENT","evidence":"Verified simulated outbox Message-ID"})
        assert len(c["outbox"])==count
        assert next(r for r in c["alerts"] if r["Alert_ID"]==alert["Alert_ID"])["Send_Status"]=="SENT"

    def test_http_token_host_revision_and_body(self):
        tmp_path=self.tmp_path
        store=SandboxStore(tmp_path/"sandbox.sqlite3")
        token="test-token"
        # Get a free local address before the handler starts accepting requests.
        server=ThreadingHTTPServer(("127.0.0.1",0),handler_for(store,token,"127.0.0.1"))
        host=f"127.0.0.1:{server.server_port}"
        server.RequestHandlerClass=handler_for(store,token,host)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            url="http://"+host
            with urlopen(url+"/api/state") as response:
                data=json.load(response)
                assert response.headers["X-Frame-Options"]=="DENY"
            for path,expected in (("/",b"Operations Sandbox"),("/app.js",b"async function perform"),("/style.css",b".sidebar")):
                with urlopen(url+path) as response:
                    assert expected in response.read()
                    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
            def post(headers,body):
                return urlopen(Request(url+"/api/action",data=json.dumps(body).encode(),headers={"Content-Type":"application/json",**headers}),timeout=5)
            body={"revision":data["revision"],"action":"run"}
            with self.assertRaises(HTTPError) as e:post({},body)
            assert e.exception.code==403
            with self.assertRaises(HTTPError) as e:post({"X-Sandbox-Token":token,"Origin":"https://untrusted.test"},body)
            assert e.exception.code==403
            with post({"X-Sandbox-Token":token},body) as response:
                assert json.load(response)["revision"]==data["revision"]+1
            with self.assertRaises(HTTPError) as e:post({"X-Sandbox-Token":token},body)
            assert e.exception.code==409
        finally:
            server.shutdown();server.server_close();thread.join(2)

    def test_forecast_strict_due_time(self):
        s,m=fixture({"PORTAL-A"});s.tables["Task_Master"][0]["Due_Time"]="17:00"
        tick(s,m,at())
        r=find(report(s,at(16,50)),"PORTAL-A")
        assert r["next_alert"]["at"]==stamp(at(17)+timedelta(seconds=1))
        assert not run_once(s,at(17),dry_run=True)["plans"]
        assert run_once(s,at(17,1),dry_run=True)["plans"][0]["kind"]=="MANAGER_ALERT"

    def test_forecast_weekly_digest_after_escalation(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at(17));tick(s,m,at(17,d=1))
        r=find(report(s,at(18,d=1)),"PORTAL-A")
        assert r["next_alert"]["kind"]=="WEEKLY_DIGEST"
        assert r["next_alert"]["at"]==stamp(at(9,d=7))

    def test_forecast_held_delivery(self):
        tmp_path=self.tmp_path
        store=SandboxStore(tmp_path/"sandbox.sqlite3");a=store.read()
        b=store.mutate(a["revision"],{"action":"fault","mode":"lost","minutes":10})
        held=next(r for r in b["report"]["open_cycles"] if r["next_alert"]["state"]=="RESERVED_REVIEW_REQUIRED")
        assert held["next_alert"]["kind"]=="EMPLOYEE_REMINDER"
        assert held["next_alert"]["alert_id"]

    def test_reconcile_sent_without_delivered_members(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at())
        s.tables["Alert_Log"][0]["Delivered_Cycle_IDs"]=""
        assert any(f["code"]=="SENT_WITHOUT_MEMBERS" for f in report(s,at())["findings"])

