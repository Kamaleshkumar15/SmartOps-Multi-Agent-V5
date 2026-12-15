"""Read-only operational intelligence. Every forecast uses the production SLA policy.

No mail, Gemini, network calls, or repository changes occur in this module.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from config import parse_stamp, stamp
from models import Task, Cycle
from cycles import due_at, status_at
from sla import thresholds, action, weekly_due, week_bucket
from schema import FLAGS

WAITING = {"PENDING", "RETRY_READY", "MANUAL_READY"}
ATTENTION = {"REVIEW_REQUIRED", "FAILED"}

def build_tasks(snapshot, cfg):
    tasks = {}
    for row in snapshot.rows("Task_Master"):
        t = Task.from_row(row, cfg)
        if t.id in tasks:
            raise ValueError("Duplicate Task_ID")
        tasks[t.id] = t
    return tasks

def ledger_index(snapshot):
    records = defaultdict(list)
    for row in snapshot.rows("Alert_Log"):
        if row["Send_Status"] == "DEMO_SEEDED":
            continue
        for cid in str(row["Cycle_IDs"]).split(","):
            records[(cid, row["Alert_Type"])].append(row)
    return records

def reservation(index, cid, kind, at):
    return next((r for r in index.get((cid, kind), [])
                 if kind != "WEEKLY_DIGEST" or r["Date_Bucket"] == week_bucket(at)), None)

def forecast(row, task, cfg, now, index):
    """Earliest future policy eligibility, not an email delivery promise.

    Existing reservations block new sends. Attention states are shown separately
    because a human may need to resolve them before anything can be retried.
    """
    c = Cycle.from_row(row)
    if c.completed_at:
        return {"kind": None, "at": None, "state": "COMPLETED"}
    if not task.active:
        return {"kind": None, "at": None, "state": "INACTIVE"}
    if not cfg.email_enabled:
        return {"kind": None, "at": None, "state": "EMAIL_DISABLED"}
    times = thresholds(c, task, cfg)
    # The production manager rule requires strictly past Due_Time.
    times["MANAGER_ALERT"] = cfg.roll(max(times["MANAGER_ALERT"], due_at(c, cfg) + timedelta(seconds=1)))
    candidates = {now, *times.values()}
    candidates.add(cfg.roll(now))
    candidates.add(cfg.roll(cfg.at(c.due, cfg.reminder)))
    # Weekly summaries occur in later weeks, never the escalation week.
    if cfg.weekly_enabled and c.escalated_at:
        monday = now.date() - timedelta(days=now.weekday())
        for week in range(3):
            candidate = cfg.next_working(monday + timedelta(days=cfg.weekly_day + 7 * week))
            candidates.add(cfg.at(candidate, cfg.reminder))
    for at in sorted(t for t in candidates if t >= now):
        # Status is projected exactly as the next engine run would refresh it.
        future = dict(row, Status=status_at(c, cfg, at))
        projected = Cycle.from_row(future)
        kind = action(projected, task, future, cfg, at)
        if not kind and weekly_due(projected, cfg, at):
            kind = "WEEKLY_DIGEST"
        if not kind:
            continue
        existing = reservation(index, c.id, kind, at)
        if existing:
            state = existing["Send_Status"]
            if state in WAITING | ATTENTION:
                earliest = at
                if state == "PENDING" and existing["Last_Attempt_At"]:
                    recovery_at = cfg.roll(parse_stamp(existing["Last_Attempt_At"]) +
                                           timedelta(minutes=cfg.recovery_minutes))
                    earliest = max(at, recovery_at)
                return {"kind": kind, "at": stamp(earliest),
                        "state": "RESERVED_" + state, "alert_id": existing["Alert_ID"]}
            continue
        return {"kind": kind, "at": stamp(at), "state": "ELIGIBLE_NOW" if at == now else "UPCOMING"}
    return {"kind": None, "at": None, "state": "NO_NEW_STAGE"}

def reconcile(snapshot, tasks, cfg):
    """Non-destructive audit: detect ledger/flag drift and completion inconsistencies."""
    findings = []
    def add(level, code, cycle, description):
        findings.append({"severity": level, "code": code, "cycle_id": cycle, "description": description})
    rows = snapshot.rows("Task_Tracker")
    ids = Counter(str(r["Cycle_ID"]) for r in rows)
    index = {str(r["Cycle_ID"]): r for r in rows}
    open_by_task = Counter()
    sent = {}
    for entry in snapshot.rows("Alert_Log"):
        if entry["Send_Status"] != "SENT":
            continue
        kind = entry["Alert_Type"]
        if kind not in FLAGS:
            continue
        if not entry["Delivered_Cycle_IDs"]:
            add("ERROR", "SENT_WITHOUT_MEMBERS", "", "Confirmed delivery has no recorded delivered-cycle membership.")
            continue
        for cid in str(entry["Delivered_Cycle_IDs"]).split(","):
            if not cid:
                continue
            if cid not in index:
                add("ERROR", "ORPHAN_DELIVERY", cid, "Sent alert references a missing cycle.")
                continue
            key = (cid, FLAGS[kind])
            sent[key] = entry["Sent_At"]
            if not index[cid][FLAGS[kind]]:
                add("ERROR", "MISSING_FLAG", cid, f"Confirmed {kind} delivery has no tracker flag.")
            elif index[cid][FLAGS[kind]] != entry["Sent_At"]:
                add("WARN", "FLAG_TIMESTAMP_DRIFT", cid, f"{kind} flag differs from confirmed delivery.")
    for row in rows:
        cid = str(row["Cycle_ID"])
        if ids[cid] > 1:
            add("ERROR", "DUPLICATE_CYCLE", cid, "Cycle ID occurs more than once.")
        task = tasks.get(str(row["Task_ID"]))
        if not task:
            add("ERROR", "ORPHAN_CYCLE", cid, "Task master record missing.")
            continue
        try:
            c = Cycle.from_row(row)
        except (ValueError, TypeError, KeyError):
            add("ERROR", "INVALID_CYCLE", cid, "Cycle ID, date, status or completion stamp is inconsistent.")
            continue
        if c.completed_at:
            if not row["Completed_By"] or not row["Completion_Proof_Snapshot"]:
                add("ERROR", "INCOMPLETE_COMPLETION_AUDIT", cid, "Completion stamp has no recorded actor or proof snapshot.")
            if row["Proof_Required"] == "TICKET" and str(row["Ticket_ID_or_Link"]).strip() != str(row["Completion_Proof_Snapshot"]).strip():
                add("WARN", "PROOF_CHANGED_AFTER_COMPLETION", cid, "Editable proof differs from the immutable completion snapshot.")
        else:
            open_by_task[c.task_id] += 1
            if row["Employee"] != task.employee:
                add("WARN", "ASSIGNMENT_CHANGED", cid, "Existing row employee differs from the current master assignment.")
            if not task.active:
                add("INFO", "INACTIVE_OPEN_CYCLE", cid, "Inactive task retains an unfinished historical cycle.")
        if c.acknowledged_at and not row["Acknowledged_By"]:
            add("ERROR", "ACK_ACTOR_MISSING", cid, "Acknowledgement timestamp has no recorded manager.")
        for flag in FLAGS.values():
            if row[flag] and (cid, flag) not in sent:
                add("INFO" if c.task_id.startswith("DEMO-") else "WARN",
                    "FLAG_WITHOUT_LEDGER", cid, f"{flag} has no matching confirmed delivered-cycle membership.")
    for task_id, count in open_by_task.items():
        if count > 1:
            add("ERROR", "MULTIPLE_OPEN_CYCLES", task_id, f"{count} unfinished cycles exist for one recurring task.")
    try:
        from safety import validate_ledger
        validate_ledger(snapshot)
    except (TypeError, KeyError, ValueError):
        add("ERROR", "LEDGER_CONTRACT", "", "Alert ledger failed identity, membership or timestamp validation.")
    rank = {"ERROR": 0, "WARN": 1, "INFO": 2}
    return sorted(findings, key=lambda r: (rank[r["severity"]], r["code"], r["cycle_id"]))

def build_report(snapshot, cfg, now):
    """Summarize persisted history plus projected open status as of now (IST)."""
    now = now.astimezone(cfg.tz)
    tasks = build_tasks(snapshot, cfg)
    ledger = ledger_index(snapshot)
    by_employee = defaultdict(Counter)
    overview = Counter()
    delays = []
    records = []
    for row in snapshot.rows("Task_Tracker"):
        try:
            c = Cycle.from_row(row)
            task = tasks[c.task_id]
        except (ValueError, TypeError, KeyError):
            continue  # Report identifies malformed rows via reconciliation.
        status = status_at(c, cfg, now)
        employee = row["Employee"]
        counts = by_employee[employee]
        overview[status] += 1
        counts[status] += 1
        due = due_at(c, cfg)
        hours = round(max(0, (now - due).total_seconds() / 3600), 2)
        if c.completed_at:
            delay = max(0, (c.completed_at - due).total_seconds() / 3600)
            delays.append(delay)
            counts["on_time"] += int(c.completed_at <= due)
            overview["on_time"] += int(c.completed_at <= due)
            continue
        if status in {"Overdue", "Escalated"}:
            risk = "CRITICAL" if status == "Escalated" or hours >= cfg.escalation_hours else "HIGH"
        elif due <= now + timedelta(hours=24):
            risk = "DUE_WITHIN_24H"
        else:
            risk = "UPCOMING"
        if not task.active:
            risk = "INACTIVE"
        counts["open"] += 1
        if row["Proof_Valid"] == "N":
            counts["invalid_proof"] += 1
        if c.manager_alert_at and not c.acknowledged_at:
            counts["unacknowledged"] += 1
        counts["critical"] += int(risk == "CRITICAL")
        records.append({"cycle_id": c.id, "task": row["Task_Name"], "employee": employee,
                        "stored_status": c.status, "status": status, "due_at": stamp(due),
                        "hours_overdue": hours, "risk": risk, "proof_required": row["Proof_Required"],
                        "proof_invalid": row["Proof_Valid"] == "N",
                        "acknowledged": bool(c.acknowledged_at),
                        "next_alert": forecast(row, task, cfg, now, ledger)})
    order = {"CRITICAL": 0, "HIGH": 1, "DUE_WITHIN_24H": 2, "UPCOMING": 3, "INACTIVE": 4}
    records.sort(key=lambda r: (order[r["risk"]], r["due_at"], r["cycle_id"]))
    employee_summary = []
    for name, c in sorted(by_employee.items()):
        employee_summary.append({"employee": name, "open": c["open"], "pending": c["Pending"],
          "overdue": c["Overdue"], "escalated": c["Escalated"], "scheduled": c["Scheduled"],
          "completed": c["Completed"], "on_time": c["on_time"],
          "on_time_pct": round(100 * c["on_time"] / c["Completed"], 1) if c["Completed"] else None,
          "unacknowledged": c["unacknowledged"], "invalid_proof": c["invalid_proof"], "critical": c["critical"]})
    deliveries = Counter(r["Send_Status"] for r in snapshot.rows("Alert_Log"))
    completed = overview["Completed"]
    return {"as_of": stamp(now), "test_mode": cfg.test_mode, "email_enabled": cfg.email_enabled,
            "working_day": cfg.working(now.date()), "summary": {
              "open": len(records), "pending": overview["Pending"], "overdue": overview["Overdue"],
              "escalated": overview["Escalated"], "scheduled": overview["Scheduled"],
              "completed": completed, "on_time": overview["on_time"],
              "on_time_pct": round(100 * overview["on_time"] / completed, 1) if completed else None,
              "avg_completion_delay_hours": round(sum(delays) / len(delays), 2) if delays else None,
              "unacknowledged": sum(r["unacknowledged"] for r in employee_summary),
              "invalid_proof": sum(r["invalid_proof"] for r in employee_summary),
              "delivery_backlog": sum(deliveries[s] for s in WAITING),
              "delivery_attention": sum(deliveries[s] for s in ATTENTION),
              "sent_digests": deliveries["SENT"]},
            "employees": employee_summary, "open_cycles": records,
            "delivery_states": dict(deliveries), "findings": reconcile(snapshot, tasks, cfg)}
