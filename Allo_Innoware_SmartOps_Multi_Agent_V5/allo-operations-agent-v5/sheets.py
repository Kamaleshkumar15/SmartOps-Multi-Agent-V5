"""Header-mapped batched Sheets repository, and a fully offline fake."""
import copy,json,os,time,logging
from schema import SCHEMAS,INPUTS,REVIEW_INPUTS
def col(n):
    out=""
    while n:n,r=divmod(n-1,26);out=chr(65+r)+out
    return out
def cell(v):
    if v is None or v=="":return {}
    k="boolValue" if isinstance(v,bool) else "numberValue" if isinstance(v,(int,float)) else "stringValue"
    return {"userEnteredValue":{k:v if k!="stringValue" else str(v)}}
def make_row(name,values):return {k:values.get(k,"") for k in SCHEMAS[name]}
class Snapshot:
    def __init__(self,tables):
        self.tables=copy.deepcopy(tables);self.original=copy.deepcopy(tables)
    def rows(self,name):return self.tables[name]
    def append(self,name,row):
        r=make_row(name,row);self.rows(name).append(r);return r
    def changes(self):
        for name,rows in self.tables.items():
            old=self.original[name]
            if len(rows)<len(old):raise ValueError("Deletion is forbidden")
            for i,r in enumerate(rows[:len(old)]):
                for k,v in r.items():
                    if v!=old[i][k]:
                        if name=="Task_Tracker" and k in INPUTS:raise ValueError(f"Engine cannot edit user input {k}")
                        if name=="Delivery_Review" and k in REVIEW_INPUTS:raise ValueError(f"Engine cannot edit review input {k}")
                        if name not in {"Task_Tracker","Alert_Log","Run_Log","Test_Log","Delivery_Review"}:raise ValueError(f"Engine cannot edit {name}")
                        yield name,i+1,k,v
    def appended(self):
        for name,rows in self.tables.items():
            n=len(self.original[name])
            if len(rows)>n:yield name,n+1,rows[n:]
    def done(self):self.original=copy.deepcopy(self.tables)
class MemorySheet:
    def __init__(self,tables):
        self.tables={n:[make_row(n,r) for r in tables.get(n,[])] for n in SCHEMAS}
        self.tables["Lock"]=[make_row("Lock",{})]
        self.url="https://example.invalid/allo-sandbox";self.tracker_gid=123
    def load(self):return Snapshot({n:r for n,r in self.tables.items() if n!="Lock"})
    def commit(self,snap):
        for n,i,k,v in snap.changes():self.tables[n][i-1][k]=v
        for n,_,rows in snap.appended():self.tables[n].extend(copy.deepcopy(rows))
        snap.done()
    def read_config(self):return copy.deepcopy(self.tables["Config"])
    def read_lock(self):return dict(self.tables["Lock"][0])
    def write_lock(self,row):self.tables["Lock"][0]=make_row("Lock",row)
def connect():
    import gspread
    from dotenv import load_dotenv
    from google.oauth2.service_account import Credentials
    load_dotenv()
    scopes=["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/drive"]
    raw=os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON","")
    cred=Credentials.from_service_account_info(json.loads(raw),scopes=scopes) if raw else Credentials.from_service_account_file(os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE","service_account.json"),scopes=scopes)
    return gspread.authorize(cred).open_by_key(os.environ["SPREADSHEET_ID"]),cred.service_account_email
def quota(fn):
    """429 explicitly rejects the request; retry only those errors, not ambiguous writes."""
    for attempt in range(5):
        try:return fn()
        except Exception as exc:
            if getattr(getattr(exc,"response",None),"status_code",None)!=429 or attempt==4:raise
            time.sleep(min(16,2**attempt))
class GoogleSheet:
    def __init__(self,book):
        self.book=book;self.url=f"https://docs.google.com/spreadsheets/d/{book.id}/edit"
        self.meta={w.title:w for w in quota(book.worksheets)}
        self.tracker_gid=self.meta["Task_Tracker"].id;self.headers={}
    def load(self):
        names=[n for n in SCHEMAS if n!="Lock"]
        blocks=quota(lambda:self.book.values_batch_get([f"'{n}'!A:{col(len(SCHEMAS[n]))}" for n in names],params={"valueRenderOption":"UNFORMATTED_VALUE"}))["valueRanges"]
        tables={}
        for n,b in zip(names,blocks,strict=True):
            values=b.get("values",[]);h=values[0] if values else []
            if len(h)!=len(set(h)) or set(h)!=set(SCHEMAS[n]):raise ValueError(f"{n}: unexpected header set")
            self.headers[n]=h;tables[n]=[]
            for i,row in enumerate(values[1:],2):
                r=dict(zip(h,row+[""]*(len(h)-len(row))))
                if not r.get(SCHEMAS[n][0]):raise ValueError(f"{n}: blank key at row {i}")
                tables[n].append(r)
        return Snapshot(tables)
    def _update(self,n,row,column,rows):
        return {"updateCells":{"start":{"sheetId":self.meta[n].id,"rowIndex":row,"columnIndex":column},
                 "rows":[{"values":rr} for rr in rows],"fields":"userEnteredValue"}}
    def commit(self,snap):
        req=[]
        for n,i,k,v in snap.changes():req.append(self._update(n,i,self.headers[n].index(k),[[cell(v)]]))
        resized=False
        for n,start,rs in snap.appended():
            w=self.meta[n]
            if start+len(rs)>w.row_count:
                req.append({"appendDimension":{"sheetId":w.id,"dimension":"ROWS","length":max(500,start+len(rs)-w.row_count)}});resized=True
            req.append(self._update(n,start,0,[[cell(r[k]) for k in self.headers[n]] for r in rs]))
        if req:quota(lambda:self.book.batch_update({"requests":req}))
        if resized:self.meta={w.title:w for w in quota(self.book.worksheets)}
        snap.done()
    def read_config(self):
        values=quota(lambda:self.book.values_get("'Config'!A:C",params={"valueRenderOption":"UNFORMATTED_VALUE"})).get("values",[])
        h=values[0]
        if set(h)!=set(SCHEMAS["Config"]):raise ValueError("Invalid Config headers")
        return [dict(zip(h,r+[""]*(len(h)-len(r)))) for r in values[1:]]
    def read_lock(self):
        h,v=(quota(lambda:self.book.values_get("'Lock'!A1:C2",params={"valueRenderOption":"UNFORMATTED_VALUE"})).get("values",[])+[[],[]])[:2]
        if set(h)!=set(SCHEMAS["Lock"]):raise ValueError("Invalid Lock headers")
        self.headers["Lock"]=h
        return dict(zip(h,v+[""]*(len(h)-len(v))))
    def write_lock(self,row):
        h=self.headers["Lock"]
        quota(lambda:self.book.batch_update({"requests":[self._update("Lock",1,0,[[cell(row.get(k,"")) for k in h]])]}))
