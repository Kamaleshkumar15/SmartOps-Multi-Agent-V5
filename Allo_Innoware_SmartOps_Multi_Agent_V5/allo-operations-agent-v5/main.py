"""Single-run entrypoint: lease, read, deterministic state changes, outbox, run audit."""
import argparse,logging,os,uuid,json,time
from config import Settings,stamp,now_real
from sheets import GoogleSheet,connect
from locks import Lease,local_lock
from ai_writer import write_email
from agents.contracts import WorkflowState
from agents.supervisor import Supervisor
LOG=logging.getLogger("allo")
def run_once(repo,now=None,mailer=None,dry_run=False,writer=write_email,preview=False):
    # Read config before acquiring the lease, then read the operational snapshot under the lease.
    cfg=Settings.from_rows(repo.read_config())
    if dry_run:
        snap=repo.load();cfg=Settings.from_rows(snap.rows("Config"));return execute(repo,snap,cfg,now or cfg.now(),mailer,True,lambda:None,[],writer,preview)
    with Lease(repo,cfg.ttl) as lease:
        snap=repo.load();cfg=Settings.from_rows(snap.rows("Config"))
        return execute(repo,snap,cfg,now or cfg.now(),mailer,False,lease.guard,lease.events,writer)
def execute(repo,snap,cfg,now,mailer,dry_run,guard,lease_events,writer,preview=False):
    if now.tzinfo is None:
        raise ValueError("Timezone-aware now required")
    now=now.astimezone(cfg.tz)
    started=time.monotonic()
    run_id=uuid.uuid4().hex
    state=WorkflowState(snap,cfg,now,repo,guard,mailer,writer,dry_run,started+cfg.run_budget_seconds,
                        events=list(lease_events))
    audit=None
    if not dry_run:
        audit=snap.append("Run_Log",{"Run_ID":run_id,"Started":stamp(now_real()),"Outcome":"RUNNING"})
        state.commit()
    try:
        result=Supervisor(state).execute(preview)
        if not dry_run:
            result["run_id"]=run_id
        return result
    except Exception as error:
        state.errors.append(type(error).__name__+":"+str(error)[:160])
        raise
    finally:
        if audit is not None:
            if state.errors and any(snap.original[n]!=snap.tables[n] for n in snap.tables):
                # Do not replay an ambiguous data write when only the audit needs finalization.
                try:
                    fresh=repo.load()
                    audit=next(r for r in fresh.rows("Run_Log") if r["Run_ID"]==run_id)
                    state.snapshot=fresh
                except Exception:
                    LOG.error("Unable to finalize failed run audit %s",run_id)
                    audit=None
            if audit is not None:
                # Trace has aggregate counts and stage names, never ticket proof or recipient data.
                trace="AGENT_TRACE="+json.dumps(state.trace,separators=(",",":"),ensure_ascii=False)
                audit.update(Finished=stamp(now_real()),
                    Outcome="ATTENTION" if state.errors or state.counts["Review_Required"] or state.counts["Deferred_Digests"] or state.operational_summary.get("delivery_failed") else "OK",
                    Duration_Ms=round((time.monotonic()-started)*1000),**state.counts,
                    Errors=" | ".join(state.errors)[:45000],
                    Events=(trace+" | "+" | ".join(state.events))[:45000],
                    Skipped_Periods=" | ".join(state.skipped)[:45000])
                state.commit()
def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group();g.add_argument("--once",action="store_true");g.add_argument("--dry-run",action="store_true");p.add_argument("--preview-html",help="With --dry-run, export a local read-only email preview");a=p.parse_args()
    if a.preview_html and not a.dry_run:p.error("--preview-html requires --dry-run")
    from dotenv import load_dotenv
    load_dotenv();logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    try:
        book,_=connect();repo=GoogleSheet(book)
        if a.dry_run:
            result=run_once(repo,dry_run=True,preview=bool(a.preview_html))
            if a.preview_html:
                from preview import write_html
                write_html(a.preview_html,result.pop("email_previews"));LOG.info("Preview exported")
        else:
            with local_lock(os.getenv("LOCK_FILE",".allo-agent.lock")):result=run_once(repo)
        LOG.info("%s",json.dumps(result,ensure_ascii=False));return 1 if result.get("errors") or result.get("Review_Required") or result.get("Deferred_Digests") or result.get("operational_summary",{}).get("delivery_failed") else 0
    except Exception as e:LOG.error("Run failed: %s",type(e).__name__);return 1
if __name__=="__main__":raise SystemExit(main())
