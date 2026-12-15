"""Explicit live sandbox harness: real sheet writes/readback, recording transport only.

Each scenario gets new namespaced tasks. Never deletes rows. Only use a disposable
dummy-data spreadsheet, with Actions paused. SMTP and Gemini are never invoked.
"""
import copy,uuid
from config import Settings,stamp
from setup_sheet import seed_tables
from sheets import MemorySheet,quota,cell
from schema import INPUTS
from main import run_once
from mailer import RecordingMailer
from locks import Lease
from scenarios import DAY
class LiveHarness:
    def __init__(self,repo):
        self.repo=repo;self.original=repo.load()
        settings=Settings.from_rows(self.original.rows("Config"))
        if not settings.test_mode or settings.email_enabled:raise ValueError("Live sandbox requires Test_Mode=Y and Email_Enabled=N before starting.")
        if any(not str(r["Employee_Email"]).endswith("@example.com") for r in self.original.rows("Task_Master")):
            raise ValueError("Refusing to run on a non-dummy Task_Master")
        if any(r["Transport"]=="SMTP" for r in self.original.rows("Alert_Log")):raise ValueError("Refusing to use a sheet containing real SMTP history")
        self.prefix="QA-"+uuid.uuid4().hex[:9]+"-";self.serial=0
    def patch(self,snap,tab,changes):
        req=[]
        for i,k,v in changes:req.append(self.repo._update(tab,i+1,self.repo.headers[tab].index(k),[[cell(v)]]))
        if req:quota(lambda:self.repo.book.batch_update({"requests":req}))
    def append_tasks(self,snap,rows):
        start=len(snap.rows("Task_Master"))+1
        req=[];w=self.repo.meta["Task_Master"]
        if start+len(rows)>w.row_count:req.append({"appendDimension":{"sheetId":w.id,"dimension":"ROWS","length":500}})
        req.append(self.repo._update("Task_Master",start,0,[[cell(r[k]) for k in self.repo.headers["Task_Master"]] for r in rows]))
        quota(lambda:self.repo.book.batch_update({"requests":req}))
    def fixture(self,only=None,enabled=True,day=DAY):
        tables=seed_tables(day)
        if only:tables["Task_Master"]=[r for r in tables["Task_Master"] if r["Task_ID"] in only]
        shadow=MemorySheet(tables);self.serial+=1;prefix=self.prefix+str(self.serial)+"-";shadow.prefix=prefix;shadow.live_run_ids=[]
        for k,v in [("Email_Enabled","Y" if enabled else "N"),("AI_Enabled","N")]:
            next(r for r in shadow.tables["Config"] if r["Key"]==k)["Value"]=v
        snap=self.repo.load()
        self.patch(snap,"Task_Master",[(i,"Active","N") for i,r in enumerate(snap.rows("Task_Master")) if r["Active"]!="N"])
        tasks=[dict(r,Task_ID=prefix+r["Task_ID"]) for r in shadow.tables["Task_Master"]]
        self.append_tasks(snap,tasks)
        return shadow,RecordingMailer()
    def tick(self,shadow,mailer,when):
        snap=self.repo.load();prefix=shadow.prefix
        next(r for r in shadow.tables["Config"] if r["Key"]=="Test_Now_Override")["Value"]=stamp(when)
        desired={r["Key"]:r["Value"] for r in shadow.tables["Config"]}
        self.patch(snap,"Config",[(i,"Value",desired[r["Key"]]) for i,r in enumerate(snap.rows("Config")) if r["Value"]!=desired[r["Key"]]])
        wanted={prefix+r["Cycle_ID"]:r for r in shadow.tables["Task_Tracker"]}
        self.patch(snap,"Task_Tracker",[(i,k,wanted[r["Cycle_ID"]][k]) for i,r in enumerate(snap.rows("Task_Tracker")) if r["Cycle_ID"] in wanted for k in INPUTS if r[k]!=wanted[r["Cycle_ID"]][k]])
        result=run_once(self.repo,mailer=mailer);shadow.live_run_ids.append(result["run_id"])
        actual=self.repo.load()
        def unprefix(r):
            return {k:(v.replace(prefix,"") if isinstance(v,str) else v) for k,v in r.items()}
        shadow.tables["Task_Master"]=[unprefix(r) for r in actual.rows("Task_Master") if r["Task_ID"].startswith(prefix)]
        shadow.tables["Task_Tracker"]=[unprefix(r) for r in actual.rows("Task_Tracker") if r["Task_ID"].startswith(prefix)]
        shadow.tables["Alert_Log"]=[unprefix(r) for r in actual.rows("Alert_Log") if str(r["Cycle_IDs"]).startswith(prefix)]
        shadow.tables["Run_Log"]=[r for r in actual.rows("Run_Log") if r["Run_ID"] in shadow.live_run_ids]
        shadow.live_evidence={"namespace":prefix,"spreadsheet":self.repo.url,"tracker":[r for r in actual.rows("Task_Tracker") if r["Task_ID"].startswith(prefix)],"alerts":[r for r in actual.rows("Alert_Log") if str(r["Cycle_IDs"]).startswith(prefix)]}
        return result
    def cleanup(self):
        snap=self.repo.load()
        initial={r["Task_ID"]:r["Active"] for r in self.original.rows("Task_Master")}
        self.patch(snap,"Task_Master",[(i,"Active",initial.get(r["Task_ID"],"N")) for i,r in enumerate(snap.rows("Task_Master")) if r["Active"]!=initial.get(r["Task_ID"],"N")])
        old={r["Key"]:r["Value"] for r in self.original.rows("Config")}
        self.patch(snap,"Config",[(i,"Value",old[r["Key"]]) for i,r in enumerate(snap.rows("Config")) if r["Value"]!=old[r["Key"]]])
