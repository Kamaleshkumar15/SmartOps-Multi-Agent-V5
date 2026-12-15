"""Durable, credential-free training environment using the production Python engine.

Only dummy MemorySheet data and RecordingMailer are permitted. The SQLite
transaction persists the complete sandbox state, including recorded messages.
This is not a production database adapter or a replacement for Google Sheets.
"""
import json
import os
import sqlite3
import uuid
from dataclasses import asdict
from agents.contracts import SPECS
from datetime import datetime, timedelta
from contextlib import contextmanager
from pathlib import Path

from config import Settings, IST, stamp, parse_stamp
from insights import build_report
from mailer import RecordingMailer, SafeRetry, DeliveryUnknown
from main import run_once
from scenarios import fixture, cfg as set_config, at
from sheets import MemorySheet, make_row

class Conflict(ValueError):
    """Browser tried to mutate a revision that is no longer current."""

class SimulatedFault:
    is_simulated = True
    def __init__(self, recorder, mode):
        self.recorder, self.mode, self.first = recorder, mode, True
    def send(self, *args):
        if self.mode == "reject":
            raise SafeRetry("Sandbox: server rejected message before acceptance")
        self.recorder.send(*args)
        if self.first:
            self.first = False
            raise DeliveryUnknown("Sandbox: server acceptance response lost")

def _run(repo, recorder, now, fault=None):
    # Explicitly enforce safety on every invocation. This module never loads .env.
    os.environ["TEST_EMAIL_RECIPIENT"] = "sandbox@example.com"
    for key, value in (("Test_Mode", "Y"), ("Test_Now_Override", stamp(now)), ("AI_Enabled", "N"),
                       ("Email_Enabled", "Y"), ("Recovery_Policy", "MANUAL_REVIEW"), ("Manual_Review_Enabled", "Y")):
        set_config(repo, key, value)
    return run_once(repo, now, mailer=SimulatedFault(recorder, fault) if fault else recorder)

def new_state():
    repo, recorder = fixture()
    now = at(8, 50)
    result = _run(repo, recorder, now)
    return {"tables": repo.tables, "messages": recorder.messages, "clock": stamp(now), "last_run": result}

def load_entities(state):
    repo = MemorySheet(state["tables"])
    recorder = RecordingMailer()
    recorder.messages = list(state["messages"])
    return repo, recorder, parse_stamp(state["clock"])

def sandbox_view(state, revision):
    repo, recorder, now = load_entities(state)
    report = build_report(repo.load(), Settings.from_rows(repo.tables["Config"]), now)
    tasks = []
    for row in repo.tables["Task_Tracker"]:
        tasks.append({k: row[k] for k in ("Cycle_ID", "Task_Name", "Employee", "Cycle_Due_Date",
                     "Due_Time", "Status", "Proof_Required", "Ticket_ID_or_Link", "Done", "Remarks",
                     "Completed_By", "Completed_At", "Proof_Valid", "Validation_Message",
                     "Manager_Acknowledged", "Acknowledged_At", "Manager_Alert_Sent_At",
                     "Leadership_Escalated_At")})
    alerts = [{k: r[k] for k in ("Alert_ID","Alert_Type","Cycle_IDs","Subject","Send_Status","Attempts",
                  "Sent_At","Error","Generated_By","Manual_Retry_Used")} for r in repo.tables["Alert_Log"]]
    return {"revision": revision, "clock": stamp(now), "report": report, "tasks": tasks,
            "alerts": alerts, "outbox": recorder.messages, "last_run": state["last_run"],
            "agent_registry": [asdict(spec) for spec in SPECS],
            "runs": list(reversed(repo.tables["Run_Log"][-20:])),
            "reviews": repo.tables["Delivery_Review"][-20:]}

def apply_action(state, command):
    repo, recorder, now = load_entities(state)
    kind = command.get("action")
    if kind == "reset":
        return new_state()
    fault = None
    if kind == "advance":
        minutes = command.get("minutes")
        if type(minutes) is not int or not 1 <= minutes <= 31 * 24 * 60:
            raise ValueError("Advance must be 1 minute to 31 days.")
        now += timedelta(minutes=minutes)
    elif kind == "set_clock":
        raw = command.get("clock", "")
        if not isinstance(raw, str):
            raise ValueError("Invalid simulation clock.")
        value = datetime.fromisoformat(raw)
        value = value.replace(tzinfo=IST) if value.tzinfo is None else value.astimezone(IST)
        if not now <= value <= now + timedelta(days=31):
            raise ValueError("Clock can only move forward, up to 31 days at a time.")
        now = value
    elif kind in {"proof", "ack"}:
        row = next((r for r in repo.tables["Task_Tracker"] if r["Cycle_ID"] == command.get("cycle_id")), None)
        if row is None:
            raise ValueError("Cycle not found.")
        if row["Status"] == "Completed":
            raise ValueError("Completed cycle is locked in the sandbox.")
        if kind == "proof":
            proof = command.get("proof", "")
            remarks = command.get("remarks", "")
            if not isinstance(proof, str) or not isinstance(remarks, str) or len(proof) > 200 or len(remarks) > 1000:
                raise ValueError("Proof or remarks exceed the allowed length.")
            if row["Proof_Required"] == "TICKET":
                row["Ticket_ID_or_Link"] = proof
            else:
                done = command.get("done")
                if type(done) is not bool:
                    raise ValueError("Done must be a boolean.")
                row["Done"] = done
            row["Remarks"] = remarks
        else:
            if not any(row[k] for k in ("Manager_Alert_Sent_At","Manager_Reminder_Sent_At","Leadership_Escalated_At")):
                raise ValueError("No manager or leadership alert to acknowledge.")
            row["Manager_Acknowledged"] = True
    elif kind == "review":
        alert_id = command.get("alert_id")
        alert = next((r for r in repo.tables["Alert_Log"] if r["Alert_ID"] == alert_id), None)
        action = command.get("decision")
        if alert is None or alert["Send_Status"] not in {"REVIEW_REQUIRED", "FAILED"}:
            raise ValueError("Only failed or uncertain alerts can be reviewed.")
        if action not in {"CONFIRM_SENT", "RETRY_ONCE", "CANCEL"}:
            raise ValueError("Invalid review action.")
        evidence = command.get("evidence")
        if not isinstance(evidence, str) or not 12 <= len(evidence.strip()) <= 500:
            raise ValueError("Provide 12–500 characters of simulated verification evidence.")
        repo.tables["Delivery_Review"].append(make_row("Delivery_Review", {
            "Command_ID": "SIM-" + uuid.uuid4().hex, "Alert_ID": alert_id,
            "Action": action, "Evidence": evidence.strip(), "Approved": True}))
    elif kind == "fault":
        fault = command.get("mode")
        if fault not in {"lost", "reject"}:
            raise ValueError("Unknown simulated transport fault.")
        minutes = command.get("minutes", 0)
        if type(minutes) is not int or not 0 <= minutes <= 31 * 24 * 60:
            raise ValueError("Invalid fault clock advance.")
        now += timedelta(minutes=minutes)
    elif kind != "run":
        raise ValueError("Unknown action.")
    result = _run(repo, recorder, now, fault)
    return {"tables": repo.tables, "messages": recorder.messages, "clock": stamp(now), "last_run": result}

class SandboxStore:
    """Single SQLite row + optimistic browser revision, protected by BEGIN IMMEDIATE."""
    def __init__(self, database):
        self.path = Path(database)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Create private local data where the platform supports POSIX permissions.
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        with self._connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS sandbox (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, state TEXT NOT NULL)")
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT id FROM sandbox WHERE id=1").fetchone() is None:
                conn.execute("INSERT INTO sandbox VALUES (1, 0, ?)", (json.dumps(new_state()),))
    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            with conn:
                yield conn
        finally:
            conn.close()
    def read(self):
        with self._connect() as conn:
            revision, body = conn.execute("SELECT revision,state FROM sandbox WHERE id=1").fetchone()
        return sandbox_view(json.loads(body), revision)
    def mutate(self, expected_revision, command):
        if type(expected_revision) is not int:
            raise ValueError("Revision must be an integer.")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            revision, body = conn.execute("SELECT revision,state FROM sandbox WHERE id=1").fetchone()
            if revision != expected_revision:
                raise Conflict("Sandbox was changed by another tab. Reload to see the latest state.")
            updated = apply_action(json.loads(body), command)
            payload = json.dumps(updated)
            if len(payload) > 20_000_000:
                raise ValueError("Sandbox history limit reached. Reset the simulator.")
            revision += 1
            conn.execute("UPDATE sandbox SET revision=?,state=? WHERE id=1", (revision, payload))
        return sandbox_view(updated, revision)
