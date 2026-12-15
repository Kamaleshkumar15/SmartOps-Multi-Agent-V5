"""Run the eight deterministic scenarios and export real simulated readback evidence."""
import argparse,csv,json,os
from pathlib import Path
from scenarios import run_scenario
from schema import SCHEMAS
from sheets import connect,GoogleSheet
from locks import local_lock,Lease
from config import Settings
def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group();g.add_argument("--scenario",type=int,choices=range(1,9));g.add_argument("--all",action="store_true");p.add_argument("--output",default="evidence");p.add_argument("--publish-test-log",action="store_true");p.add_argument("--live-sandbox",action="store_true",help="Run against a dedicated dummy Google Sheet using recording transport");a=p.parse_args()
    os.environ["TEST_EMAIL_RECIPIENT"]="demo-inbox@example.com"
    out=Path(a.output);out.mkdir(parents=True,exist_ok=True);results=[]
    import scenarios
    harness=None;demo_lock=None
    if a.live_sandbox:
        from live_demo import LiveHarness
        book,_=connect();harness=LiveHarness(GoogleSheet(book))
        demo_lock=local_lock(os.getenv("LOCK_FILE",".allo-agent.lock"));demo_lock.__enter__()
        scenarios.fixture=harness.fixture;scenarios.tick=harness.tick
    try:
        for n in [a.scenario] if a.scenario else range(1,9):
            record,sheet,mail=run_scenario(n);results.append(record)
            data={"simulation":True,"google_sheet_readback":getattr(sheet,"live_evidence",None),"config":sheet.tables["Config"],"tracker":sheet.tables["Task_Tracker"],"alerts":sheet.tables["Alert_Log"],"runs":sheet.tables["Run_Log"],"outbox":mail.messages,"crash":getattr(sheet,"crash_evidence",None)}
            (out/f"scenario_{n}.json").write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")
            print(f'{n} PASS | {record["Test_Name"]} | {record["Actual"]}')
    finally:
        try:
            if harness:harness.cleanup()
        finally:
            if demo_lock:demo_lock.__exit__(None,None,None)
    filename="Test_Log.csv" if not a.scenario else f"Test_Log_{a.scenario}.csv"
    with (out/filename).open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=SCHEMAS["Test_Log"]);w.writeheader();w.writerows(results)
    if a.publish_test_log or a.live_sandbox:
        book,_=connect();repo=GoogleSheet(book);cfg=Settings.from_rows(repo.read_config())
        if not cfg.test_mode:raise ValueError("Publish simulation results only in Test_Mode")
        with local_lock(os.getenv("LOCK_FILE",".allo-agent.lock")),Lease(repo,cfg.ttl):
            snap=repo.load();old={str(r["Test_No"]):r for r in snap.rows("Test_Log")}
            for record in results:
                r=dict(record);r["Actual"]=("LIVE SHEET / SIMULATED MAIL: " if a.live_sandbox else "OFFLINE SIMULATION: ")+r["Actual"]
                if a.live_sandbox:r["Evidence_Link"]=repo.url
                if str(r["Test_No"]) in old:old[str(r["Test_No"])].update(r)
                else:snap.append("Test_Log",r)
            repo.commit(snap)
        # Read back published results after the write.
        readback=repo.load().rows("Test_Log")
        assert all(any(str(x["Test_No"])==str(r["Test_No"]) and x["Pass/Fail"]=="PASS" for x in readback) for r in results)
        print("Published and verified Test_Log rows from Google Sheet. Results are labelled simulated.")
    print(f"{len(results)}/{len(results)} scenarios passed; no real email sent.")
if __name__=="__main__":main()
