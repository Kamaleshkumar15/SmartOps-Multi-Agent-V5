"""Create the twelve tabs in a blank owner-created Google Sheet, with formulas and protections."""
import argparse,os
from datetime import date,timedelta
from schema import SCHEMAS,DEFAULTS
from config import Settings,now_real,email,stamp
from cycles import generate_cycles
from models import Task
from sheets import cell,col,connect,quota
from sla import stages
NAMES=list(SCHEMAS)+["My_Tasks","Manager_Dashboard","SLA_Design","Agent_Health"]
EMPLOYEES=["Employee A","Employee B","Employee C","Employee D"]
def config_rows():return [{"Key":k,"Value":v[0],"Description":v[1]} for k,v in DEFAULTS.items()]
def seed_tables(day,extra=False):
    specs=[("DAILY","Daily Operations Update","Employee A",1,"CHECKBOX","18:30"),
           ("PORTAL-A","Portal Task A","Employee B",7,"TICKET","16:30"),
           ("PORTAL-B","Portal Task B","Employee C",15,"TICKET","16:30"),
           ("PORTAL-C","Portal Task C","Employee D",30,"TICKET","16:30")]
    if extra:specs += [("DEMO-OVERDUE","Demo • overdue inventory","Employee B",7,"TICKET","16:30"),("DEMO-ESCALATED","Demo • escalated audit","Employee C",15,"TICKET","16:30"),("DEMO-ACK","Demo • acknowledged follow-up","Employee D",30,"TICKET","16:30")]
    tasks=[]
    for key,name,employee,frequency,proof,due in specs:
        tasks.append(dict(zip(SCHEMAS["Task_Master"],[key,name,employee,employee.lower().replace(" ","")+"@example.com","manager@example.com",frequency,"Y",proof,"",(day-timedelta(days=3) if key.startswith("DEMO") else day).isoformat(),due,"Y","Synthetic example: no real email sent" if key.startswith("DEMO") else "Dummy assignment"])))
    return {"Task_Master":tasks,"Config":config_rows()}
def grid(sid,r=0,end=None,c=0,ce=None):
    x={"sheetId":sid,"startRowIndex":r,"startColumnIndex":c}
    if end is not None:x["endRowIndex"]=end
    if ce is not None:x["endColumnIndex"]=ce
    return x
def update(sid,rows,r=0,c=0,formula=False):
    return {"updateCells":{"start":{"sheetId":sid,"rowIndex":r,"columnIndex":c},"rows":[{"values":[{"userEnteredValue":{"formulaValue":v}} if formula and isinstance(v,str) and v.startswith("=") else cell(v) for v in row]} for row in rows],"fields":"userEnteredValue"}}
def rgb(h):return {k:int(h[i:i+2],16)/255 for k,i in [("red",0),("green",2),("blue",4)]}
def format_header(sid,n):
    return [{"repeatCell":{"range":grid(sid,0,1,0,n),"cell":{"userEnteredFormat":{"backgroundColor":rgb("15324B"),"textFormat":{"bold":True,"foregroundColor":rgb("FFFFFF")},"wrapStrategy":"WRAP","verticalAlignment":"MIDDLE"}},"fields":"userEnteredFormat"}},
      {"updateDimensionProperties":{"range":{"sheetId":sid,"dimension":"ROWS","startIndex":0,"endIndex":1},"properties":{"pixelSize":42},"fields":"pixelSize"}},
      {"updateDimensionProperties":{"range":{"sheetId":sid,"dimension":"COLUMNS","startIndex":0,"endIndex":n},"properties":{"pixelSize":172},"fields":"pixelSize"}}]
def protected(sid,service,open_ranges=(),extra=(),range_=None,description="Automation-managed"):
    p={"range":range_ or grid(sid),"description":description,"warningOnly":False,"editors":{"users":[service,*extra]}}
    if open_ranges:p["unprotectedRanges"]=list(open_ranges)
    return {"addProtectedRange":{"protectedRange":p}}
def validation(sid,c,kind,vals=(),r=1,end=None):
    condition={"type":kind}
    if vals:condition["values"]=[{"userEnteredValue":str(v)} for v in vals]
    return {"setDataValidation":{"range":grid(sid,r,end,c,c+1),"rule":{"condition":condition,"strict":True,"showCustomUi":True}}}
def build_requests(ids,service,day,manager_editors=(),extra=True,test_window=False):
    tables=seed_tables(day,extra)
    if test_window:
        earlier=now_real()-timedelta(minutes=10)
        for t in tables["Task_Master"]:
            if not t["Task_ID"].startswith("DEMO"):t.update(Start_Date=earlier.date().isoformat(),Due_Time=earlier.strftime("%H:%M"))
        for c in tables["Config"]:
            if c["Key"] in {"Employee_Reminder_Time","Manager_Alert_Time","Daily_Task_Manager_Alert_Time"}:c["Value"]=earlier.strftime("%H:%M")
            if c["Key"]=="Working_Days":c["Value"]="Mon-Sun"
    cfg=Settings.from_rows(tables["Config"]);tasks={t["Task_ID"]:Task.from_row(t,cfg) for t in tables["Task_Master"]}
    rows,_=generate_cycles(tasks,[],cfg,now_real())
    for r in rows:
        if r["Task_ID"].startswith("DEMO"):
            historical=stamp(now_real()-timedelta(days=2))
            r["Status"]="Escalated" if r["Task_ID"]=="DEMO-ESCALATED" else "Overdue"
            if r["Task_ID"] in {"DEMO-ESCALATED","DEMO-ACK"}:r["Manager_Alert_Sent_At"]=historical
            if r["Task_ID"]=="DEMO-ESCALATED":r["Leadership_Escalated_At"]=historical
            if r["Task_ID"]=="DEMO-ACK":r.update(Manager_Acknowledged=True,Acknowledged_By=cfg.manager,Acknowledged_At=historical,Manager_Note="Synthetic demonstration history")
    tables["Task_Tracker"]=rows
    requests=[]
    for name,headers in SCHEMAS.items():
        s=ids[name];requests += [update(s,[headers]+[[r.get(k,"") for k in headers] for r in tables.get(name,[])])]+format_header(s,len(headers))
        if name=="Task_Tracker":
            h=headers.index;inputs=[grid(s,1,None,h("Ticket_ID_or_Link"),h("Remarks")+1),grid(s,1,None,h("Manager_Acknowledged"),h("Manager_Note")+1)]
            requests += [protected(s,service,inputs),protected(s,service,extra=manager_editors,range_=inputs[1],description="Managers only"),
                         validation(s,h("Done"),"BOOLEAN"),validation(s,h("Manager_Acknowledged"),"BOOLEAN"),
                         validation(s,h("Status"),"ONE_OF_LIST",["Scheduled","Pending","Overdue","Escalated","Completed"])]
            requests.append({"repeatCell":{"range":grid(s,1,None,h("Ticket_ID_or_Link"),h("Ticket_ID_or_Link")+1),"cell":{"note":"Enter one portal ticket ID matching Task_Master override or Config Ticket_Regex."},"fields":"note"}})
            for op in inputs:requests.append({"repeatCell":{"range":op,"cell":{"userEnteredFormat":{"backgroundColor":rgb("E4F5ED")}},"fields":"userEnteredFormat.backgroundColor"}})
            for status,color in [("Overdue","FBDAD5"),("Pending","FFF0BC"),("Completed","DDF2E4"),("Escalated","A32934"),("Scheduled","E7EDF1")]:
                fmt={"backgroundColor":rgb(color),"textFormat":{"bold":True}}
                if status=="Escalated":fmt["textFormat"]["foregroundColor"]=rgb("FFFFFF")
                requests.append({"addConditionalFormatRule":{"index":0,"rule":{"ranges":[grid(s,1,None,h("Status"),h("Status")+1)],"booleanRule":{"condition":{"type":"TEXT_EQ","values":[{"userEnteredValue":status}]},"format":fmt}}}})
            for i,e in enumerate(EMPLOYEES):
                requests.append({"addFilterView":{"filter":{"filterViewId":1001+i,"title":f"{e} — open tasks","range":grid(s,0,None,0,len(headers)),
                  "criteria":{str(h("Employee")):{"condition":{"type":"TEXT_EQ","values":[{"userEnteredValue":e}]}},str(h("Status")):{"hiddenValues":["Scheduled","Completed"]}}}}})
        elif name=="Delivery_Review":
            requests.extend([protected(s,service,description="Owner-only delivery reconciliation; evidence and approval required"),
                validation(s,headers.index("Action"),"ONE_OF_LIST",["CONFIRM_SENT","RETRY_ONCE","CANCEL"]),
                validation(s,headers.index("Approved"),"BOOLEAN")])
            requests.append({"repeatCell":{"range":grid(s,1,None,0,5),"cell":{"userEnteredFormat":{"backgroundColor":rgb("E4F5ED")}},"fields":"userEnteredFormat.backgroundColor"}})
            for field,note in (("Command_ID","Unique command ID, e.g. REV-001. Fill this first."),("Evidence","Non-sensitive owner attestation; 12–500 characters. Verify Gmail Sent before a retry.")):
                requests.append({"repeatCell":{"range":grid(s,1,None,headers.index(field),headers.index(field)+1),"cell":{"note":note},"fields":"note"}})
        else:requests.append(protected(s,service))
        if name=="Task_Master":
            requests.extend([validation(s,5,"ONE_OF_LIST",[1,7,15,30]),validation(s,6,"ONE_OF_LIST",["Y","N"]),validation(s,7,"ONE_OF_LIST",["TICKET","CHECKBOX"]),validation(s,11,"ONE_OF_LIST",["Y","N"])])
        for key in {"Task_Master":["Start_Date","Due_Time","Ticket_Regex"],"Task_Tracker":["Cycle_Due_Date","Due_Time","Ticket_ID_or_Link","Cadence_Date"],"Config":["Value"]}.get(name,[]):
            c=headers.index(key)
            requests.append({"repeatCell":{"range":grid(s,1,None,c,c+1),"cell":{"userEnteredFormat":{"numberFormat":{"type":"TEXT"}}},"fields":"userEnteredFormat.numberFormat"}})
    # My_Tasks selector is the only editable report cell; live proof entry always in tracker.
    s=ids["My_Tasks"];tracker=ids["Task_Tracker"]
    requests+= [update(s,[["Choose employee","Employee A"],["Task","Due date","Status","Proof required","Open tracker row"]]),
      validation(s,1,"ONE_OF_LIST",EMPLOYEES,0,1),protected(s,service,[grid(s,0,1,1,2)])]+format_header(s,5)
    query='=IFERROR(FILTER({Task_Tracker!C2:C,Task_Tracker!E2:E,Task_Tracker!G2:G,Task_Tracker!H2:H,ARRAYFORMULA(HYPERLINK("#gid='+str(tracker)+'&range=A"&ROW(Task_Tracker!A2:A),"Open row"))},Task_Tracker!D2:D=$B$1,REGEXMATCH(Task_Tracker!G2:G,"^(Pending|Overdue|Escalated)$")),"No open tasks")'
    requests += [update(s,[[query]],2,0,True),update(s,[["Edit only the linked Task_Tracker row. Filter views remain available."]],0,6)]
    # Dashboard formulas (all data derives from source tracker; no editable dashboard cells).
    s=ids["Manager_Dashboard"]
    requests += [update(s,[["Total pending","Total overdue","On-time %","Avg completion delay (hours)","Escalated","Completed without ack"],
      ['=COUNTIF(Task_Tracker!G2:G,"Pending")','=COUNTIF(Task_Tracker!G2:G,"Overdue")',
       '=IFERROR(COUNTIFS(Task_Tracker!G2:G,"Completed",Task_Tracker!AC2:AC,"Y")/COUNTIF(Task_Tracker!G2:G,"Completed"),0)',
       '=IFERROR(AVERAGEIF(Task_Tracker!G2:G,"Completed",Task_Tracker!AB2:AB),0)',
       '=COUNTIF(Task_Tracker!G2:G,"Escalated")','=IFERROR(ROWS(FILTER(Task_Tracker!A2:A,Task_Tracker!G2:G="Completed",Task_Tracker!X2:X="",((Task_Tracker!R2:R<>"")+(Task_Tracker!S2:S<>"")+(Task_Tracker!T2:T<>""))>0)),0)']],formula=True),
      update(s,[["Employee","Pending","Overdue","Oldest overdue task","Escalated","Open unacknowledged"]],3),
      protected(s,service)]+format_header(s,6)
    requests.append({"repeatCell":{"range":grid(s,1,2,2,3),"cell":{"userEnteredFormat":{"numberFormat":{"type":"PERCENT","pattern":"0.0%"}}},"fields":"userEnteredFormat.numberFormat"}})
    for r in range(5,105):
        emp=f"A{r}";prefix=f'IF({emp}="","",'
        count=lambda status:f'={prefix}COUNTIFS(Task_Tracker!D:D,{emp},Task_Tracker!G:G,"{status}"))'
        requests.append(update(s,[[f'=IFERROR(INDEX(SORT(UNIQUE(FILTER(Task_Master!C$2:C,Task_Master!C$2:C<>""))),ROW()-4),"")',
           count("Pending"),count("Overdue"),f'={prefix}IFERROR(INDEX(SORT(FILTER({{Task_Tracker!C$2:C,Task_Tracker!E$2:E}},Task_Tracker!D$2:D={emp},REGEXMATCH(Task_Tracker!G$2:G,"^(Overdue|Escalated)$")),2,TRUE),1,1),""))',
           count("Escalated"),f'={prefix}IFERROR(ROWS(FILTER(Task_Tracker!A2:A,Task_Tracker!D2:D={emp},Task_Tracker!X2:X="",Task_Tracker!N2:N="",((Task_Tracker!R2:R<>"")+(Task_Tracker!S2:S<>"")+(Task_Tracker!T2:T<>""))>0)),0))']],r-1,0,True))
    requests += [update(s,[["Awaiting acknowledgement","Employee","Task","Status","First alert","Tracker row"]],3,7),
      update(s,[['=IFERROR(FILTER({Task_Tracker!A2:A,Task_Tracker!D2:D,Task_Tracker!C2:C,Task_Tracker!G2:G,Task_Tracker!R2:R,ARRAYFORMULA(HYPERLINK("#gid='+str(tracker)+'&range=A"&ROW(Task_Tracker!A2:A),"Review"))},Task_Tracker!N2:N="",Task_Tracker!X2:X="",((Task_Tracker!R2:R<>"")+(Task_Tracker!S2:S<>"")+(Task_Tracker!T2:T<>""))>0),"No open unacknowledged alerts")']],4,7,True),
      update(s,[["Cycle ID","Acknowledged at","Completed at","Ack → complete","Hours to ack","Hours to resolve"]],3,14),
      update(s,[['=IFERROR(FILTER({Task_Tracker!A2:A,Task_Tracker!X2:X,Task_Tracker!N2:N,ARRAYFORMULA(IF(Task_Tracker!X2:X="","Not acknowledged",IF(Task_Tracker!N2:N="","Open","Completed"))),ARRAYFORMULA(IFERROR((VALUE(LEFT(Task_Tracker!X2:X,10))+TIMEVALUE(MID(Task_Tracker!X2:X,12,8))-VALUE(LEFT(Task_Tracker!R2:R,10))-TIMEVALUE(MID(Task_Tracker!R2:R,12,8)))*24,"")),ARRAYFORMULA(IFERROR((VALUE(LEFT(Task_Tracker!N2:N,10))+TIMEVALUE(MID(Task_Tracker!N2:N,12,8))-VALUE(LEFT(Task_Tracker!R2:R,10))-TIMEVALUE(MID(Task_Tracker!R2:R,12,8)))*24,""))},Task_Tracker!A2:A<>""),"No cycles")']],4,14,True)]
    s=ids["SLA_Design"]
    timing=stages(cfg)
    lookup=lambda key:f'VLOOKUP("{key}",Config!A:B,2,FALSE)'
    timing[0][1]="="+lookup("Employee_Reminder_Time")
    timing[1][1]="="+lookup("Manager_Alert_Time")+'&" / "&'+lookup("Daily_Task_Manager_Alert_Time")
    timing[2][1]='="+"&'+lookup("Manager_Reminder_After_Hours")+'&"h"'
    timing[3][1]='="+"&'+lookup("Leadership_Escalation_After_Hours")+'&"h"'
    timing[4][1]="="+lookup("Weekly_Digest_Day")
    requests += [update(s,[["Stage","Timing","Condition","Reasoning"]]+timing,formula=True),protected(s,service)]+format_header(s,4)
    # Live operational control plane. Formula-only; no AI or hidden actions.
    s=ids["Agent_Health"];alert_gid=ids["Alert_Log"];review_gid=ids["Delivery_Review"]
    f=lambda tab,k:tab+"!"+col(SCHEMAS[tab].index(k)+1)+"2:"+col(SCHEMAS[tab].index(k)+1)
    statuses=f("Alert_Log","Send_Status")
    finished=f("Run_Log","Finished")
    outcome=f("Run_Log","Outcome")
    last=f'IFERROR(LOOKUP(2,1/({finished}<>""),{finished}),"")'
    age=f'IF(B2="","",ROUND((NOW()-DATEVALUE(LEFT(B2,10))-TIMEVALUE(MID(B2,12,8)))*1440,1))'
    requests += [update(s,[["Health","Last run finished (IST)","Heartbeat age (min)","Outbox backlog","Review / failed","Last run outcome"],
        ['=IF(B2="","NOT RUN",IF(OR(C2>IFERROR(VLOOKUP("Health_Heartbeat_Minutes",Config!A:B,2,FALSE),30),E2>0,F2="ATTENTION"),"ATTENTION","OK"))',
         "="+last,"="+age,
         f'=COUNTIF({statuses},"PENDING")+COUNTIF({statuses},"RETRY_READY")+COUNTIF({statuses},"MANUAL_READY")',
         f'=COUNTIF({statuses},"REVIEW_REQUIRED")+COUNTIF({statuses},"FAILED")',
         f'=IFERROR(LOOKUP(2,1/({finished}<>""),{outcome}),"")']],formula=True),protected(s,service)]+format_header(s,6)
    requests += [update(s,[["Last duration (ms)","Last SMTP attempts","Last deferred digests","AI messages generated","Template messages generated","Unprocessed review commands"],
        [f'=IFERROR(LOOKUP(2,1/({finished}<>""),{f("Run_Log",k)}),"")' for k in ("Duration_Ms","Delivery_Attempts","Deferred_Digests","AI_Generated","Template_Generated")]+
        [f'=COUNTIFS({f("Delivery_Review","Command_ID")},"<>",{f("Delivery_Review","Result")},"")']],3,0,True),
        update(s,[["Alert ID","Type","State","Failure class","Last attempt","Open ledger row"]],6),
        update(s,[[f'=IFERROR(FILTER({{{f("Alert_Log","Alert_ID")},{f("Alert_Log","Alert_Type")},{statuses},{f("Alert_Log","Failure_Class")},{f("Alert_Log","Last_Attempt_At")},ARRAYFORMULA(HYPERLINK("#gid={alert_gid}&range=A"&ROW({f("Alert_Log","Alert_ID")}),"Review"))}},REGEXMATCH({statuses},"^(FAILED|REVIEW_REQUIRED|PENDING|RETRY_READY|MANUAL_READY)$")),"No open deliveries")']],7,0,True),
        update(s,[[f'=HYPERLINK("#gid={review_gid}","Open owner delivery review")']],3,7,True),
        update(s,[["Review only after checking Gmail Sent / test evidence. No automatic claim of receipt."]],4,7)]
    for status,color in [("OK","DDF2E4"),("ATTENTION","FBDAD5"),("NOT RUN","FFF0BC")]:
        requests.append({"addConditionalFormatRule":{"index":0,"rule":{"ranges":[grid(s,1,2,0,1)],"booleanRule":{"condition":{"type":"TEXT_EQ","values":[{"userEnteredValue":status}]},"format":{"backgroundColor":rgb(color),"textFormat":{"bold":True}}}}}})
    return requests
def setup(book,service,day,managers=(),extra=True,test_window=False):
    ws=quota(book.worksheets)
    if len(ws)!=1 or ws[0].get_all_values():raise ValueError("Use a NEW blank spreadsheet. Existing content is never overwritten.")
    taken={ws[0].id};ids={}
    for i,n in enumerate(NAMES,2000):
        while i in taken:i+=100
        ids[n]=i;taken.add(i)
    req=[{"updateSpreadsheetProperties":{"properties":{"timeZone":"Asia/Kolkata","locale":"en_US"},"fields":"timeZone,locale"}}]
    for n,id_ in ids.items():
        req.append({"addSheet":{"properties":{"sheetId":id_,"title":n,"gridProperties":{"rowCount":2000,"columnCount":max(30,len(SCHEMAS.get(n,[]))),"frozenRowCount":1}}}})
    req+=build_requests(ids,service,day,managers,extra,test_window)
    # Only the initial empty tab is removed; engine never deletes data rows.
    req.append({"deleteSheet":{"sheetId":ws[0].id}})
    quota(lambda:book.batch_update({"requests":req}))
    return ids
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--start-date",type=date.fromisoformat,default=now_real().date());p.add_argument("--manager-editor",action="append",default=[]);p.add_argument("--clean",action="store_true");p.add_argument("--test-window",action="store_true");a=p.parse_args()
    b,s=connect();setup(b,s,a.start_date,[email(x) for x in a.manager_editor],not a.clean,a.test_window)
    print("Initialized:",b.url,"(Email_Enabled=N)")
if __name__=="__main__":main()
