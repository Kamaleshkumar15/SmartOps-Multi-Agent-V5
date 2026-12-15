"""Typed entities wrap immutable business records and raw Sheet rows."""
from dataclasses import dataclass
from datetime import date,time,datetime
from typing import Mapping
import re
from config import email,yes,clock,parse_stamp
@dataclass(frozen=True)
class Task:
    id:str; name:str; employee:str; employee_email:str; manager_email:str; frequency:int
    working_only:bool; proof:str; regex:str; start:date; due_time:time; active:bool
    @classmethod
    def from_row(cls,r,cfg):
        key=str(r["Task_ID"])
        if not re.fullmatch(r"[A-Za-z0-9_-]+",key):raise ValueError("Invalid Task_ID")
        frequency=int(r["Frequency_Days"])
        if frequency not in (1,7,15,30) or r["Proof_Type"] not in ("TICKET","CHECKBOX"):raise ValueError(f"Invalid task {key}")
        regex=str(r["Ticket_Regex"] or cfg.regex);re.compile(regex)
        if not r["Task_Name"] or not r["Employee_Name"]:raise ValueError("Missing task/employee name")
        return cls(key,str(r["Task_Name"]),str(r["Employee_Name"]),email(r["Employee_Email"]),email(r["Manager_Email"] or cfg.manager),
                   frequency,yes(r["Daily_Working_Days_Only"]),r["Proof_Type"],regex,date.fromisoformat(str(r["Start_Date"])),clock(r["Due_Time"]),yes(r["Active"]))
@dataclass(frozen=True)
class Cycle:
    id:str; task_id:str; due:date; cadence:date; due_time:time; status:str
    completed_at:datetime|None; acknowledged_at:datetime|None; manager_alert_at:datetime|None; escalated_at:datetime|None
    @classmethod
    def from_row(cls,r):
        get=lambda k:parse_stamp(r[k]) if r[k] else None
        due=date.fromisoformat(str(r["Cycle_Due_Date"]))
        cycle=cls(str(r["Cycle_ID"]),str(r["Task_ID"]),due,date.fromisoformat(str(r["Cadence_Date"] or due)),clock(r["Due_Time"]),
                  str(r["Status"]),get("Completed_At"),get("Acknowledged_At"),get("Manager_Alert_Sent_At"),get("Leadership_Escalated_At"))
        if cycle.id!=f"{cycle.task_id}|{due}" or cycle.status not in {"Scheduled","Pending","Overdue","Escalated","Completed"} or bool(cycle.completed_at)!=(cycle.status=="Completed"):
            raise ValueError(f"Invalid cycle identity/state {cycle.id}")
        return cycle
@dataclass(frozen=True)
class AlertRecord:
    id:str; kind:str; dedup_key:str; cycle_ids:tuple[str,...]; recipient:str; status:str
    @classmethod
    def from_row(cls,r):
        return cls(str(r["Alert_ID"]),str(r["Alert_Type"]),str(r["Dedup_Key"]),tuple(str(r["Cycle_IDs"]).split(",")),str(r["Recipient"]),str(r["Send_Status"]))
