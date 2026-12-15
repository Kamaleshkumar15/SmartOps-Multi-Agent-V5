"""Hands-off, credential-free end-to-end replay using 10-minute IST ticks."""
import os
from collections import Counter
from contextlib import contextmanager
from datetime import timedelta
from config import stamp
from scenarios import fixture, cfg, tick, row, at, DAY

@contextmanager
def sandbox_recipient():
    old = os.environ.get("TEST_EMAIL_RECIPIENT")
    os.environ["TEST_EMAIL_RECIPIENT"] = "sandbox@example.com"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("TEST_EMAIL_RECIPIENT", None)
        else:
            os.environ["TEST_EMAIL_RECIPIENT"] = old

def require(condition, message):
    if not condition:
        raise AssertionError(message)

def replay():
    """Virtual scheduled runs with deterministic simulated human inputs.

    No .env load, Sheets connection, SMTP, or Gemini. Run the real supervisor
    on every slot. Dummy entries stand in for the employee/manager actions.
    """
    with sandbox_recipient():
        repo, mailer = fixture()
        cfg(repo, "AI_Enabled", "N")
        cfg(repo, "Recovery_Policy", "MANUAL_REVIEW")
        clock, end = at(8,50), at(17,d=1)
        checkpoints = {}
        timeline = []
        activity = {at(10): "ENTER_PORTAL_TICKET", at(12): "TICK_DAILY_CHECKBOX",
                    at(17,10): "ACKNOWLEDGE_PORTAL_B"}
        while clock <= end:
            human = activity.get(clock)
            if human == "ENTER_PORTAL_TICKET":
                row(repo,"PORTAL-A")["Ticket_ID_or_Link"]="OPS-501"
            elif human == "TICK_DAILY_CHECKBOX":
                row(repo,"DAILY")["Done"]=True
                row(repo,"DAILY")["Remarks"]="Dummy group update posted"
            elif human == "ACKNOWLEDGE_PORTAL_B":
                row(repo,"PORTAL-B")["Manager_Acknowledged"]=True
            result=tick(repo,mailer,clock)
            require(not result["errors"],"Replay encountered a delivery error")
            slot={"clock":stamp(clock), "human_input":human,
                  "cycles_created":result["Cycles_Created"],
                  "completions":result["Completions_Processed"],
                  "simulated_emails":result["Emails_Sent"],
                  "operational_summary":result["operational_summary"]}
            timeline.append(slot)
            if human or clock in (at(8,50),at(),at(17),at(5,d=1),at(17,d=1)):
                checkpoints[stamp(clock)]={**slot,"agent_trace":result["agent_trace"]}
            clock += timedelta(minutes=10)
        rows=repo.tables["Task_Tracker"];ledger=repo.tables["Alert_Log"]
        require(row(repo,"PORTAL-A")["Status"]=="Completed","Ticket proof not completed")
        require(row(repo,"DAILY")["Status"]=="Completed","Daily checkbox not completed")
        require(row(repo,"PORTAL-A",DAY+timedelta(days=7))["Status"]=="Scheduled","Anchored next cycle missing")
        require(row(repo,"PORTAL-B")["Acknowledged_At"],"Manager acknowledgement missing")
        require(row(repo,"PORTAL-B")["Status"]=="Escalated" and row(repo,"PORTAL-C")["Status"]=="Escalated","Unresolved leadership escalation missing")
        first_manager = [a for a in ledger if a["Alert_Type"]=="MANAGER_ALERT" and a["Send_Status"]=="SENT"]
        require(len(first_manager)==1 and len(first_manager[0]["Cycle_IDs"].split(","))==2,"Manager digest did not consolidate")
        nudges=[a for a in ledger if a["Alert_Type"]=="MANAGER_REMINDER" and a["Send_Status"]=="SENT"]
        require(len(nudges)==1 and nudges[0]["Cycle_IDs"]==row(repo,"PORTAL-C")["Cycle_ID"],"Acknowledgement did not suppress nudge")
        escalations=[a for a in ledger if a["Alert_Type"]=="LEADERSHIP_ESCALATION" and a["Send_Status"]=="SENT"]
        require(len(escalations)==1 and len(escalations[0]["Cycle_IDs"].split(","))==2,"Leadership digest did not consolidate")
        before=(len(rows),len(ledger),len(mailer.messages),sum(bool(r["Completed_At"]) for r in rows))
        for _ in range(5):
            result=tick(repo,mailer,end)
            require(not result["errors"],"Repeated run failed")
        after=(len(repo.tables["Task_Tracker"]),len(repo.tables["Alert_Log"]),len(mailer.messages),
               sum(bool(r["Completed_At"]) for r in repo.tables["Task_Tracker"]))
        require(before==after,"Duplicate cycle, completion or email on replay")
        return {
            "mode":"OFFLINE_SIMULATION","interval_minutes":10,"scheduled_ticks":len(timeline),"repeat_ticks":5,
            "result":"PASS","stage_counts":dict(Counter(r["Alert_Type"] for r in ledger if r["Send_Status"]=="SENT")),
            "rows":after[0],"ledger_entries":after[1],"recorded_emails":after[2],"completed_cycles":after[3],
            "duplicate_check":{"before":before,"after":after},"checkpoints":checkpoints,"timeline":timeline,
            "notes":"Human actions are scripted dummy inputs. No real communication, spreadsheet writes or LLM calls."
        }
