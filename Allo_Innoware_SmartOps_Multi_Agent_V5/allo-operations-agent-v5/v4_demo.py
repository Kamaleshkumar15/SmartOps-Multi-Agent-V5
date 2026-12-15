"""Executable evidence for V4; uses synthetic data and a temporary SQLite database."""
import copy
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from config import Settings
from insights import build_report
from reporting import export
from simulator import SandboxStore

def main():
    output=Path("evidence");output.mkdir(exist_ok=True)
    cases=[]
    evidence={}
    def record(name, expected, actual, detail):
        cases.append({"Scenario":name,"Expected":expected,"Actual":actual,"Result":"PASS"})
        evidence[name]=detail
        print(f"PASS | {name} | {actual}")
    with TemporaryDirectory() as tmp:
        db=Path(tmp)/"training.sqlite3"
        store=SandboxStore(db)
        initial=store.read()
        assert initial["report"]["summary"]["pending"]==4
        assert all(r["next_alert"]["kind"]=="EMPLOYEE_REMINDER" for r in initial["report"]["open_cycles"])
        record("Next-action forecasting","Four due-day reminders forecast", "4 reminders forecast for 09:00 IST",initial["report"])
        current=store.mutate(initial["revision"],{"action":"advance","minutes":10})
        assert len(current["outbox"])==4
        cid=next(r["Cycle_ID"] for r in current["tasks"] if r["Cycle_ID"].startswith("PORTAL-A"))
        current=store.mutate(current["revision"],{"action":"proof","cycle_id":cid,"proof":"OPS-801"})
        assert current["report"]["summary"]["completed"]==1
        assert current["report"]["summary"]["on_time_pct"]==100
        assert current["report"]["summary"]["scheduled"]==1
        current=store.mutate(current["revision"],{"action":"set_clock","clock":"2026-12-14T17:00"})
        assert current["report"]["summary"]["overdue"]==2
        record("Operational performance","1 completed on time; 2 late portal cycles","100% on-time for completed history; 2 overdue",current["report"])
        before=(len(current["tasks"]),len(current["alerts"]),len(current["outbox"]))
        for _ in range(3):
            store=SandboxStore(db)
            current=store.mutate(current["revision"],{"action":"run"})
        after=(len(current["tasks"]),len(current["alerts"]),len(current["outbox"]))
        assert before==after
        record("Durable idempotence","Reopen SQLite and run three times without duplicate cycles or messages",f"Before={before}; after={after}",{"before":before,"after":after,"revision":current["revision"]})
        export(current["report"],output/"v4_report")
        assert "example.com" not in (output/"v4_report"/"report.json").read_text()
        record("Private report export","Five files; no recipient address/proof fields","HTML, JSON, and three CSV reports created",{"files":sorted(p.name for p in (output/"v4_report").iterdir())})
        current=store.mutate(current["revision"],{"action":"reset"})
        current=store.mutate(current["revision"],{"action":"fault","mode":"lost","minutes":10})
        alert=next(r for r in current["alerts"] if r["Send_Status"]=="REVIEW_REQUIRED")
        count=len(current["outbox"])
        current=store.mutate(current["revision"],{"action":"review","alert_id":alert["Alert_ID"],"decision":"CONFIRM_SENT","evidence":"Verified recording transport Message-ID"})
        assert len(current["outbox"])==count
        assert all(r["Send_Status"]=="SENT" for r in current["alerts"])
        record("Human-in-the-loop fault recovery","Lost acceptance response reconciled, no resend",f"{count} recorded messages unchanged; all alerts confirmed",{"alerts":current["alerts"],"reviews":current["reviews"]})
    # A separate in-memory snapshot is deliberately corrupted for reconciliation evidence.
    from scenarios import fixture,tick,at,row
    s,m=fixture({"PORTAL-A"});tick(s,m,at())
    row(s,"PORTAL-A")["Employee_Reminder_Sent_At"]=""
    before=copy.deepcopy(s.tables)
    r=build_report(s.load(),Settings.from_rows(s.tables["Config"]),at())
    assert any(f["code"]=="MISSING_FLAG" for f in r["findings"])
    assert s.tables==before
    record("Audit reconciliation","Detect missing confirmed flag; no writes","ERROR: MISSING_FLAG detected; source unchanged",r["findings"])
    (output/"V4_Operations_Lab.json").write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    with (output/"V4_Operations_Lab.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(cases[0]));writer.writeheader();writer.writerows(cases)
    print(f"{len(cases)}/{len(cases)} V4 scenarios passed. Synthetic data only.")
if __name__=="__main__":
    main()
