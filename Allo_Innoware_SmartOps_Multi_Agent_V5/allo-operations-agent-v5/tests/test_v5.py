"""Specialist boundaries, supervisor traces and Python automation regression tests."""
import copy
import io
from contextlib import redirect_stdout, redirect_stderr
import json
import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from agents.communication import CommunicationAgent
from agents.contracts import SPECS
from ai_writer import write_email, WRITING_PROFILES
from automation import main, sanitized_result, write_json
from agent_replay import replay
from config import Settings
from main import run_once
from scenarios import at, fixture, cfg, row, tick
from scheduler import run_loop
from simulator import SandboxStore

class FakeClock:
    def __init__(self):
        self.now=0.0
    def monotonic(self):
        return self.now
    def wait(self,seconds):
        self.now+=seconds
        return False

class V5Tests(unittest.TestCase):
    def setUp(self):
        p=patch.dict(os.environ,{"TEST_EMAIL_RECIPIENT":"sandbox@example.com","GEMINI_API_KEY":"fake"})
        p.start();self.addCleanup(p.stop)

    def test_specialist_pipeline_order_and_actual_output(self):
        s,m=fixture({"PORTAL-A"})
        result=tick(s,m,at())
        names=[t["agent"] for t in result["agent_trace"]]
        self.assertEqual(names,["integrity","recurrence","acknowledgement","completion","recurrence","pending_monitor",
                                "delivery_review","sla_planner","delivery","communication","reporting"])
        self.assertEqual(len(set(names)),len(SPECS))
        planner=next(t for t in result["agent_trace"] if t["agent"]=="sla_planner")
        self.assertEqual(planner["metrics"]["employee_reminders"],1)
        self.assertEqual(result["Emails_Sent"],1)
        self.assertEqual(result["operational_summary"]["pending"],1)
        trace=next(t for t in result["agent_trace"] if t["agent"]=="communication")
        self.assertEqual(trace["metrics"]["template_worded"],1)
        self.assertEqual(trace["metrics"]["employee_reminder_template"],1)

    def test_trace_saved_in_run_log(self):
        s,m=fixture({"PORTAL-A"});r=tick(s,m,at())
        raw=s.tables["Run_Log"][-1]["Events"].split(" | ",1)[0]
        self.assertTrue(raw.startswith("AGENT_TRACE="))
        trace=json.loads(raw.removeprefix("AGENT_TRACE="))
        self.assertEqual(trace,r["agent_trace"])
        self.assertNotIn("example.com",raw)
        self.assertNotIn("PORTAL-A",raw)

    def test_dry_run_skips_side_effect_agents(self):
        s,m=fixture({"PORTAL-A"});before=copy.deepcopy(s.tables)
        with patch("agents.specialists.GmailMailer",side_effect=AssertionError("SMTP should be disabled")):
            result=run_once(s,at(17),dry_run=True,preview=True)
        self.assertEqual(s.tables,before)
        self.assertFalse(m.messages)
        statuses={r["agent"]:r["state"] for r in result["agent_trace"]}
        self.assertEqual(statuses["delivery_review"],"SKIPPED")
        self.assertEqual(statuses["communication"],"SKIPPED")
        self.assertEqual(statuses["delivery"],"SKIPPED")
        self.assertEqual(result["plans"][0]["kind"],"MANAGER_ALERT")

    def test_integrity_failure_stops_before_sending(self):
        s,m=fixture({"PORTAL-A"});tick(s,m,at())
        row(s,"PORTAL-A")["Employee_Reminder_Sent_At"]=""
        count=len(m.messages)
        with self.assertRaisesRegex(ValueError,"MISSING_FLAG"):
            tick(s,m,at(17))
        self.assertEqual(len(m.messages),count)
        self.assertEqual(s.tables["Run_Log"][-1]["Outcome"],"ATTENTION")
        raw=s.tables["Run_Log"][-1]["Events"].split(" | ",1)[0]
        trace=json.loads(raw.removeprefix("AGENT_TRACE="))
        self.assertEqual([t["agent"] for t in trace],["integrity"])
        self.assertEqual(trace[0]["state"],"FAILED")

    def test_disabled_email_agent_skipped(self):
        s,m=fixture({"PORTAL-A"},False);r=tick(s,m,at())
        d=next(t for t in r["agent_trace"] if t["agent"]=="delivery")
        self.assertEqual(d["reason"],"EMAIL_DISABLED")
        self.assertFalse(m.messages)

    def test_communication_provider_cannot_change_routing_or_task_rows(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"AI_Enabled","Y")
        def injected(kind,context,cfg):
            context["items"][0]["task"]="DESTROY STATE"
            return {"subject":"Misroute","body_text":"Hello","body_html":"<p>Hello</p>",
                    "generated_by":"AI","recipient":"thirdparty@example.com"}
        r=run_once(s,at(),mailer=m,writer=injected)
        self.assertEqual(r["AI_Generated"],0)
        self.assertEqual(r["Template_Generated"],1)
        self.assertEqual(len(m.messages),1)
        self.assertEqual(s.tables["Task_Tracker"][0]["Task_Name"],s.tables["Task_Master"][0]["Task_Name"])
        self.assertNotIn("DESTROY STATE",m.messages[0]["body"])
        self.assertEqual(s.tables["Alert_Log"][0]["Actual_Recipient"],"sandbox@example.com")

    def test_fake_gemini_wording_only(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"AI_Enabled","Y")
        def injected(kind,context,cfg):
            def fake(_kind,payload,_cfg):
                item=payload["items"][0]
                self.assertNotIn("link",item);self.assertNotIn("cycle",item)
                return {"subject":"Please review","body":item["employee"]+": "+item["task"]}
            return write_email(kind,context,cfg,request=fake)
        r=run_once(s,at(),mailer=m,writer=injected)
        self.assertEqual(r["AI_Generated"],1)
        a=s.tables["Alert_Log"][0]
        self.assertEqual(a["Generated_By"],"AI")
        self.assertEqual(a["Alert_Type"],"EMPLOYEE_REMINDER")
        self.assertIn(row(s,"PORTAL-A")["Cycle_ID"],a["Body_Text"])
        self.assertEqual(a["Actual_Recipient"],"sandbox@example.com")

    def test_ai_fallback_unfounded_numbers_or_addresses(self):
        s,m=fixture({"PORTAL-A"});cfg(s,"AI_Enabled","Y")
        settings=Settings.from_rows(s.tables["Config"])
        context={"items":[{"employee":"Employee B","task":"Portal Task A","cycle":"T|2026-12-14","due":"2026-12-14 16:30",
                           "status":"Pending","hours_overdue":0,"link":"https://example.invalid"}],"count":1}
        for text in ["Employee B Portal Task A must pay 99999","Employee B Portal Task A contact attacker@example.com",
                     "Employee B Portal Task A https://evil.example"]:
            with self.subTest(text=text):
                r=write_email("employee_reminder",context,settings,request=lambda *_:{"subject":"Review","body":text})
                self.assertEqual(r["generated_by"],"TEMPLATE")

    def test_disabled_communication_never_calls_injected_ai(self):
        s,m=fixture({"PORTAL-A"})
        def injected(*args):
            raise AssertionError("AI called in disabled mode")
        with patch("agents.communication.write_email",wraps=write_email) as fallback:
            r=run_once(s,at(),mailer=m,writer=injected)
        self.assertEqual(r["Template_Generated"],1)
        self.assertEqual(fallback.call_count,1)

    def test_sanitized_trace_contains_only_counts(self):
        s,m=fixture({"PORTAL-A"});r=tick(s,m,at())
        data=json.dumps(sanitized_result(r))
        for forbidden in ("@example.com","PORTAL-A","Employee B","Portal Task A","Body_Text"):
            self.assertNotIn(forbidden,data)

    def test_fixed_scheduler_runs_exact_cadence(self):
        clock=FakeClock();starts=[];ticks=[]
        def job():starts.append(clock.now);clock.now+=3;return True
        rc=run_loop(job,600,max_runs=4,monotonic=clock.monotonic,wait=clock.wait,on_tick=ticks.append)
        self.assertEqual(rc,0);self.assertEqual(starts,[0,600,1200,1800])
        self.assertEqual([t.sequence for t in ticks],[1,2,3,4])

    def test_scheduler_skips_overrun_slots(self):
        clock=FakeClock();starts=[];ticks=[]
        def job():
            starts.append(clock.now)
            clock.now+=1250 if len(starts)==1 else 1
            return True
        run_loop(job,600,max_runs=2,monotonic=clock.monotonic,wait=clock.wait,on_tick=ticks.append)
        self.assertEqual(starts,[0,1800]);self.assertEqual(ticks[0].skipped_slots,2)

    def test_scheduler_recovers_after_job_failure(self):
        clock=FakeClock();calls=[];ticks=[]
        def job():
            calls.append(clock.now)
            if len(calls)==1:raise RuntimeError("private credential detail")
            return True
        rc=run_loop(job,600,max_runs=2,monotonic=clock.monotonic,wait=clock.wait,on_tick=ticks.append)
        self.assertEqual(rc,1);self.assertEqual(ticks[0].error_type,"RuntimeError")
        self.assertEqual(ticks[1].outcome,"OK")
        self.assertEqual(calls,[0,600])

    def test_scheduler_stops_gracefully(self):
        clock=FakeClock();stop=Event();calls=[]
        def job():calls.append(1);stop.set();return True
        self.assertEqual(run_loop(job,600,stop=stop,monotonic=clock.monotonic,wait=clock.wait),0)
        self.assertEqual(len(calls),1)

    def test_scheduler_invalid_interval(self):
        for value in (0,-1,float("nan"),float("inf")):
            with self.subTest(value=value),self.assertRaises(ValueError):
                run_loop(lambda:True,value,max_runs=1)

    def test_replay_is_network_free_and_idempotent(self):
        with patch("sheets.connect",side_effect=AssertionError),patch("mailer.GmailMailer.send",side_effect=AssertionError):
            result=replay()
        self.assertEqual(result["result"],"PASS")
        self.assertEqual(result["scheduled_ticks"],194)
        self.assertEqual(result["repeat_ticks"],5)
        self.assertEqual(result["duplicate_check"]["before"],result["duplicate_check"]["after"])
        self.assertEqual(result["stage_counts"]["LEADERSHIP_ESCALATION"],1)
        self.assertEqual(result["recorded_emails"],8)

    def test_dashboard_actual_agents_registry_and_trace(self):
        with TemporaryDirectory() as tmp:
            store=SandboxStore(Path(tmp)/"test.sqlite3")
            before=store.read();after=store.mutate(before["revision"],{"action":"advance","minutes":10})
            self.assertEqual(len(after["agent_registry"]),10)
            self.assertEqual(after["last_run"]["Emails_Sent"],4)
            self.assertTrue(after["last_run"]["agent_trace"])
            self.assertEqual(next(t for t in after["last_run"]["agent_trace"] if t["agent"]=="communication")["metrics"]["template_worded"],4)

    def test_worker_default_is_offline(self):
        with TemporaryDirectory() as tmp,patch("automation.replay",return_value={"result":"PASS","timeline":[],"checkpoints":{}}) as demo:
            outfile=Path(tmp)/"trace.json"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["--output",str(outfile)]),0)
            demo.assert_called_once()
            self.assertEqual(json.loads(outfile.read_text())["result"],"PASS")

    def test_worker_rejects_watch_without_explicit_live(self):
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit) as e:
            main(["--watch"])
        self.assertEqual(e.exception.code,2)

    def test_atomic_trace_export(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"trace.json"
            write_json(path,{"old":1});write_json(path,{"new":2})
            self.assertEqual(json.loads(path.read_text()),{"new":2})
            self.assertEqual(len(list(Path(tmp).iterdir())),1)

    def test_policy_plan_consumed_once_by_delivery(self):
        from alerts import plan
        s,m=fixture({"PORTAL-A"})
        with patch("agents.specialists.plan",wraps=plan) as planner,patch("alerts.plan",side_effect=AssertionError("Unapproved replan")):
            result=run_once(s,at(),mailer=m)
        self.assertEqual(planner.call_count,1)
        self.assertEqual(result["Emails_Sent"],1)

    def test_distinct_writing_profiles_cover_every_alert_kind(self):
        self.assertEqual(set(WRITING_PROFILES),{"EMPLOYEE_REMINDER","MANAGER_ALERT","MANAGER_REMINDER","LEADERSHIP_ESCALATION","WEEKLY_DIGEST"})
        self.assertEqual(len(set(WRITING_PROFILES.values())),5)
        s,m=fixture({"PORTAL-A"});result=tick(s,m,at(17))
        trace=next(r for r in result["agent_trace"] if r["agent"]=="communication")
        self.assertEqual(trace["metrics"]["manager_alert_template"],1)
