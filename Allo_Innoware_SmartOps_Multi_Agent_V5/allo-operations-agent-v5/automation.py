"""SmartOps supervisor plus Python automation worker.

Default is a one-shot credential-free replay. Real Sheet access is opt-in.
Run the local worker OR GitHub Actions, never both against the same spreadsheet.
"""
import argparse
import json
import logging
import os
import signal
from dataclasses import asdict
from pathlib import Path
from threading import Event
from agents.contracts import SPECS
from agent_replay import replay
from scheduler import run_loop

LOG=logging.getLogger("allo.automation")

def write_json(path: Path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic replacement in the same directory, preventing partial local reports.
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as file:
        name=file.name
        try:
            json.dump(data,file,indent=2,ensure_ascii=False)
            file.write("\n")
        except Exception:
            file.close()
            Path(name).unlink(missing_ok=True)
            raise
    try:
        os.replace(name,path)
    finally:
        Path(name).unlink(missing_ok=True)

def sanitized_result(result):
    """Trace output safe for logging: no names, recipient, cycle IDs, proofs or bodies."""
    return {"run_id":result.get("run_id"),"dry_run":result.get("dry_run",False),
            "metrics":{k:result[k] for k in ("Cycles_Created","Completions_Processed","Emails_Sent",
                    "Delivery_Attempts","Deferred_Digests","Reviews_Applied","Review_Required","AI_Generated","Template_Generated")},
            "error_count":len(result.get("errors",[])),
            "planned_digest_count":len(result.get("plans",[])),
            "agent_trace":result["agent_trace"],"operational_summary":result["operational_summary"]}

def live_job(dry_run, output=None):
    from sheets import connect, GoogleSheet
    from main import run_once
    book,_=connect()
    repo=GoogleSheet(book)
    # The supervisor verifies integrity under the lease from a single operational
    # snapshot. Run doctor.py separately at setup and before hosted deployment.
    result=run_once(repo,dry_run=dry_run)
    summary=sanitized_result(result)
    if output:
        write_json(output,summary)
    LOG.info("%s",json.dumps(summary,ensure_ascii=False))
    return not (summary["error_count"] or summary["metrics"]["Review_Required"] or
                summary["metrics"]["Deferred_Digests"] or summary["operational_summary"]["delivery_failed"])

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--demo",action="store_true",help="Run the complete offline 10-minute timeline (default)")
    mode.add_argument("--agents",action="store_true",help="List actual supervisor capabilities")
    mode.add_argument("--live",action="store_true",help="Explicitly connect to configured Google Sheets")
    p.add_argument("--watch",action="store_true",help="Run the live Python scheduler continuously")
    p.add_argument("--once",action="store_true",help="Run one live tick")
    p.add_argument("--dry-run",action="store_true",help="Read-only live preview, no commit or Gemini")
    p.add_argument("--interval-seconds",type=int,default=600,help="Live watch interval, 60–3600 seconds")
    p.add_argument("--max-runs",type=int,help="Optional positive limit for live watch")
    p.add_argument("--output",type=Path,help="Save offline evidence or last live aggregate trace JSON")
    args=p.parse_args(argv)
    if args.watch and args.once:
        p.error("Choose --watch or --once")
    if (args.watch or args.once or args.dry_run or args.max_runs is not None) and not args.live:
        p.error("Scheduling flags require explicit --live")
    if args.live and not (args.once or args.watch or args.dry_run):
        p.error("--live requires --once, --watch or --dry-run")
    if args.dry_run and args.watch:
        p.error("--dry-run is a one-time read-only operation")
    if args.max_runs is not None and (not args.watch or args.max_runs<=0):
        p.error("--max-runs requires --watch and must be positive")
    if not 60<=args.interval_seconds<=3600:
        p.error("--interval-seconds must be between 60 and 3600")
    if args.agents:
        print(json.dumps([asdict(spec) for spec in SPECS],indent=2))
        return 0
    if not args.live:
        report=replay()
        output=args.output or Path("evidence")/"V5_Agent_Replay.json"
        write_json(output,report)
        print(json.dumps({k:v for k,v in report.items() if k not in {"timeline","checkpoints"}},indent=2))
        print(f"Full agent trace: {output}")
        return 0
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    try:
        from dotenv import load_dotenv
        from locks import local_lock
        load_dotenv()
        if args.dry_run:
            return int(not live_job(True,args.output))
        # One lock for the entire local worker life. Do not mix with Actions.
        with local_lock(os.getenv("LOCK_FILE",".allo-agent.lock")):
            if not args.watch:
                return int(not live_job(False,args.output))
            stop=Event()
            signal.signal(signal.SIGINT,lambda *_:stop.set())
            if hasattr(signal,"SIGTERM"):
                signal.signal(signal.SIGTERM,lambda *_:stop.set())
            return run_loop(lambda:live_job(False,args.output),args.interval_seconds,max_runs=args.max_runs,
                            stop=stop,on_tick=lambda t:LOG.info("Scheduler %s",json.dumps(asdict(t))))
    except Exception as error:
        LOG.error("Automation stopped: %s",type(error).__name__)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
