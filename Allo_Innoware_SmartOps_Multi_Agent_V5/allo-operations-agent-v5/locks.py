"""Advisory sheet lease plus local exclusive lock. GitHub concurrency is the primary hosted lock."""
import os,uuid
from pathlib import Path
from contextlib import contextmanager
from datetime import timedelta
from config import now_real,parse_stamp,stamp
@contextmanager
def local_lock(path):
    p=Path(path)
    try:fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:raise RuntimeError("Local lock exists; confirm no active process before removing it") from None
    try:
        with os.fdopen(fd,"w") as f:f.write(str(os.getpid()))
        yield
    finally:p.unlink(missing_ok=True)
class Lease:
    def __init__(self,sheet,ttl,clock=now_real):
        self.sheet=sheet;self.ttl=timedelta(minutes=ttl);self.clock=clock;self.owner=uuid.uuid4().hex;self.events=[]
    def __enter__(self):
        row=self.sheet.read_lock();now=self.clock()
        if row.get("Owner"):
            if not row.get("Expires_At") or parse_stamp(row["Expires_At"])>now:raise RuntimeError("Sheet lease is held by another run")
            self.events.append("Expired lease taken over")
        self.sheet.write_lock({"Owner":self.owner,"Acquired_At":stamp(now),"Expires_At":stamp(now+self.ttl)})
        self.guard();return self
    def guard(self):
        r=self.sheet.read_lock();now=self.clock()
        if r.get("Owner")!=self.owner or not r.get("Expires_At") or parse_stamp(r["Expires_At"])<=now:raise RuntimeError("Lost/expired sheet lease")
        if parse_stamp(r["Expires_At"])-now<self.ttl/2:
            self.sheet.write_lock({"Owner":self.owner,"Acquired_At":r["Acquired_At"],"Expires_At":stamp(now+self.ttl)})
            if self.sheet.read_lock().get("Owner")!=self.owner:raise RuntimeError("Lost lease during renewal")
    def __exit__(self,*exc):
        if self.sheet.read_lock().get("Owner")==self.owner:self.sheet.write_lock({})
