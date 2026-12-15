"""Read-only readiness and health check, with no SMTP or Gemini calls."""
import argparse,importlib.util,json,os
from pathlib import Path
from config import Settings,now_real
from health import health_report
from safety import validate_ledger,before_live
from models import Task
from setup_sheet import NAMES,seed_tables
from sheets import MemorySheet,GoogleSheet,connect

def inspect(repo,live=False):
    issues=[];report={"mode":"LIVE_READ_ONLY" if live else "OFFLINE"}
    def issue(level,code,message):issues.append({"level":level,"code":code,"message":message})
    try:
        snap=repo.load();cfg=Settings.from_rows(snap.rows("Config"));validate_ledger(snap)
        tasks={}
        for r in snap.rows("Task_Master"):
            t=Task.from_row(r,cfg)
            if t.id in tasks:raise ValueError("Duplicate task ID")
            tasks[t.id]=t
        from cycles import generate_cycles
        generate_cycles(tasks,snap.rows("Task_Tracker"),cfg,cfg.now())
        before_live(snap,tasks,cfg,None)
        report.update(health_report(snap,cfg))
        # Aggregate counts only: GitHub readiness artifacts must not expose task names or IDs.
        from insights import reconcile
        from collections import Counter
        audit_counts=Counter(f["severity"] for f in reconcile(snap,tasks,cfg))
        report["reconciliation_counts"]=dict(audit_counts)
        if audit_counts["ERROR"]:issue("ERROR","AUDIT_INTEGRITY","Reconciliation found critical tracker/ledger inconsistencies. Run reporting.py --live privately.")
        if audit_counts["WARN"]:issue("WARN","AUDIT_DRIFT","Reconciliation found historical or assignment drift. Inspect the private report.")
        if cfg.email_enabled:
            if cfg.test_mode:
                try:cfg.recipient("ignored@example.com")
                except ValueError:issue("ERROR","TEST_INBOX","Valid TEST_EMAIL_RECIPIENT required.")
            if not os.getenv("GMAIL_ADDRESS") or not os.getenv("GMAIL_APP_PASSWORD"):
                issue("ERROR","SMTP_CONFIG","SMTP account or app password not configured.")
        else:issue("INFO","EMAIL_OFF","Email delivery intentionally disabled.")
        if cfg.ai_enabled and not os.getenv("GEMINI_API_KEY"):issue("WARN","AI_FALLBACK","Gemini key absent; deterministic template fallback will be used.")
        if not cfg.test_mode and cfg.recovery_policy!="MANUAL_REVIEW":issue("WARN","UNCERTAIN_RESEND","Consider MANUAL_REVIEW for production to avoid automatic uncertain resend.")
        if report["needs_review"]:issue("WARN","OUTBOX_REVIEW","Review failed/uncertain delivery rows.")
        if report["health"]=="ATTENTION":issue("WARN","HEALTH_ATTENTION","Inspect Agent_Health and Run_Log.")
        if live:
            missing=set(NAMES)-set(repo.meta)
            if missing:issue("ERROR","TABS_MISSING","Required report tabs missing: "+", ".join(sorted(missing)))
            lease=repo.read_lock()
            if lease.get("Owner"):
                from config import parse_stamp
                issue("WARN","LOCK_PRESENT","Lease is active or stale; verify scheduler before manual run.")
    except Exception as error:
        issue("ERROR","CONTRACT",type(error).__name__+": "+str(error)[:180])
    report["issues"]=issues
    report["ready"]=not any(i["level"]=="ERROR" for i in issues)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group();g.add_argument("--offline",action="store_true");g.add_argument("--live",action="store_true");p.add_argument("--output",type=Path);a=p.parse_args()
    if a.live:
        try:
            from dotenv import load_dotenv
            load_dotenv();book,_=connect();report=inspect(GoogleSheet(book),True)
        except Exception as error:
            report={"mode":"LIVE_READ_ONLY","ready":False,"issues":[{"level":"ERROR","code":"CONNECTION","message":"Unable to authenticate/open Sheet: "+type(error).__name__}]}
    else:
        report=inspect(MemorySheet(seed_tables(now_real().date())))
        report["runtime_dependencies"]={name:importlib.util.find_spec(name) is not None for name in ("gspread","requests","dotenv","tenacity","pytest")}
        report["note"]="Offline readiness checks only. Missing runtime dependencies or credentials require setup before live operation."
    out=json.dumps(report,indent=2,ensure_ascii=False)
    print(out)
    if a.output:a.output.write_text(out+"\n",encoding="utf-8")
    return 0 if report["ready"] else 2
if __name__=="__main__":raise SystemExit(main())
