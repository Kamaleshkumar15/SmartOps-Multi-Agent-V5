# Allo Innoware Operations Agent V4
## Upgrade guide and advanced implementation

V4 adds operational intelligence, integrity reconciliation and a persistent training environment on top of the existing Google Sheets + Python agent. It is **not** a separate production task tracker. The live company workflow continues to use Google Sheets as the sole employee and manager entry point. No schema changes from V3 are necessary.

### Architecture

```text
           PRODUCTION                                TRAINING (offline)
 Google Sheets: 12 protected tabs            Local browser: 127.0.0.1:8765
    Task_Master / Task_Tracker                      JSON commands + revision
    Config / Alert_Log / Delivery_Review                        |
                    |                                  sandbox SQLite state
                    |                                       MemorySheet
                    +----------------------+-------------------+
                                           |
                         deterministic Python engine
                  cycles -> proof -> acknowledgement -> SLA
                                           |
                         persisted outbox -> transport adapter
                                   /                     \
                              Gmail SMTP              RecordingMailer
                                  |
                     optional Gemini email wording ONLY

 Read-only snapshot -> insights.py -> forecasting, KPI, audit
                                   -> reporting.py -> HTML/JSON/CSV
                                   -> dashboard -> sandbox UI only
```

### Added code and functionality

| Module | Implementation |
|---|---|
| insights.py | Timezone-aware projection of the next eligible notification stage using existing thresholds and action rules; respects holidays, sent flags and ledger reservations. Priority ordering, risk buckets, employee KPIs, ledger/flag reconciliation and proof/assignment drift. |
| reporting.py | Read-only offline or Google Sheets report. Exports five files. Escapes HTML and spreadsheet-formula-leading CSV cells. Excludes proof values, recipients, email bodies and URLs. |
| simulator.py | SQLite transaction, optimistic revision, local dummy MemorySheet, forward-only clock, actual rule execution, recorded mail, proof/acknowledgement and owner fault review. |
| dashboard.py + dashboard/ | Loopback-only localhost web server with static responsive frontend. HTTP token, host/origin verification, JSON size limits, CSP, no external dependencies or credentials. |
| doctor.py | Counts integrity findings without leaking task/cycle identifiers into GitHub readiness reports. Critical findings fail preflight. |
| config.py | Rejects invalid soft run budgets and budgets at or beyond the advisory lease TTL. |
| v4_demo.py | Six scripted advanced cases with actual result assertions; JSON and CSV evidence. |
| tests/test_v4.py | 33 new automated checks plus existing 51 regression cases. |
| ui_smoke.py | Optional Playwright end-to-end desktop/mobile test and screenshots; browser runtime must be installed. |
| .github/workflows/ci.yml | Credentials-free push/PR CI with Python 3.11, tests, reports and browser smoke test. Existing 10-minute production workflow remains. |

### Run it on Windows 10 or 11

From extracted folder in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe dashboard.py
```

Open http://127.0.0.1:8765 in your browser. Do not bind the training server to a public interface. Use Ctrl+C to stop. State is stored locally in .sandbox/training.sqlite3. Run the same command again to resume the session. Reset demo clears this dummy-only state, not a real spreadsheet. You can use START_DASHBOARD.ps1 instead if your normal PowerShell execution policy permits scripts. No .env is needed for the sandbox.

### Demonstrate the assignment in 5 minutes

1. Overview starts at a fixed **simulated** Monday, 14 Dec 2026 at 08:50 IST; four pending dummy tasks. Advance 10 minutes, then inspect the four consolidated employee emails (one per dummy employee) under Email outbox.
2. Task tracker: enter a valid ticket such as OPS-123 for Portal Task A; Save proof & run. The completed cycle is stamped and the next +7-day cycle appears.
3. Mark the Daily Operations Update checkbox if you want to demonstrate completed WhatsApp proof.
4. Advance to 17:00 IST; manager gets one digest for unresolved portal cycles. Acknowledge one in the tracker. Acknowledgement records the assigned manager's identity and the clock; it does not complete the task.
5. Move to 19:00 if daily task remains open; the daily manager digest is now eligible. Move to next day at 05:00 for the portal nudge, then 17:00 for the portal leadership escalation, then 19:00 for the daily escalation. Each only happens when policy eligibility and recorded flags allow.
6. Run agent three times at the same clock. Task counts, completion timestamps and alert counts stay stable; Run_Log grows intentionally.
7. Audit & runs: inspect integrity findings, real-wall-clock execution records and export report JSON.
8. Reset demo, Email outbox > fault lab: set advance minutes=10 and choose Simulate lost response. It marks the first accepted-but-uncertain simulated digest REVIEW_REQUIRED while later digests are recorded. Open the outbox and verify the matching simulated record. Approve CONFIRM_SENT with evidence (at least 12 characters); the ledger is confirmed without resending. A rejection can be simulated similarly; only simulated approvals are accepted.

### Standalone operational intelligence reports

Offline:

```powershell
.\.venv\Scripts\python.exe reporting.py --offline --output reports
.\.venv\Scripts\python.exe v4_demo.py
```

Open reports/report.html, or use priority_queue.csv, employee_performance.csv and audit_findings.csv. report.json contains the same data in machine-readable form. A live report requires private Google credentials and the Sheet ID. Follow SETUP.md first, then run:

```powershell
.\.venv\Scripts\python.exe reporting.py --live --output reports
```

The report reads the existing V3/V4 schema only; never sends mail or calls Gemini and does not require SMTP credentials. It returns code 1 when reconciliation finds an ERROR. The report files still contain employee names and task labels; keep them private. None of these exports are uploaded by the production workflow. In GitHub production readiness artifacts only reconciliation counts are included.

### How forecasting and KPIs work

- Status projection is the same monotonic status calculation used by the scheduling engine. It does not change the stored Sheet status until the next scheduled run.
- Next stage is the earliest eligible policy time from the deterministic SLA thresholds, including strict due-time comparison, manager acknowledgement, holidays and working days. Ledger states distinguish future eligibility from an existing reservation.
- CRITICAL is a rule-based priority indicator for escalated or long-overdue open cycles; it is not an AI probability or an alert decision. The delivery engine still applies the original rules.
- On-time rate = completed cycles stamped no later than their due time / all completed cycles. Empty denominator displays no percentage. Avg delay hours counts zero for on-time completions. Open count includes scheduled cycles; overdue excludes escalated because they are separate status buckets. Inactive open cycles are labeled INACTIVE rather than removed.
- The forecast is a policy estimate, not an exact guaranteed send time. Scheduler jitter, run budgets, delivery retries, changed configuration, inactive tasks and newly completed proof may alter delivery. A more urgent stage may supersede an older reserved stage. Weekly forecast checks the nearby working schedule, not an indefinite future horizon.
- Audit findings identify potential inconsistencies. ERROR blocks doctor preflight; WARN/INFO require human inspection. No automatic repair, data deletion or sending is performed. DEMO flags without ledger are INFO because the dummy sample history intentionally represents seeded records.

### Test matrix

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe demo.py --all
.\.venv\Scripts\python.exe advanced_demo.py
.\.venv\Scripts\python.exe v4_demo.py
.\.venv\Scripts\python.exe doctor.py --offline
```

Optional actual browser test:

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe ui_smoke.py
```

### Verification and limitations

- Verified offline: 84 pytest tests (51 inherited, 33 new); original 8/8 assignment cases, 5/5 V3 extension cases and 6/6 V4 cases; JavaScript syntax; HTTP API asset serving and token/origin/revision controls.
- The available local interpreter was Python 3.12. The project targets 3.11; GitHub CI specifies 3.11.
- The headless browser executable was absent in this workspace, so visual rendering and end-to-end interactions were not executed here. The browser test is included and must be run before claiming browser verification.
- No actual Google spreadsheet has been created or shared in this turn. No live Gmail or Gemini credentials granted; no external emails or API calls sent. Follow SETUP.md to provision and test a fresh production Sheet or reuse a V3 Sheet with matching headers. Check protections and formulas in Google's UI, test SMTP and Gemini in a controlled inbox, then deploy the hosted scheduler.
- SQLite is sandbox-only. Not intended as a multi-user or internet-facing server. Production concurrency still relies on the GitHub single-writer group plus advisory lease, not a distributed transaction. Gmail acceptance and Sheet commits cannot be exactly atomic: manual review is safer for uncertain deliveries. Gmail acceptance does not guarantee reading/delivery.
- Do not publish live reports in a public GitHub repository. Never include .env, service account keys, app passwords or API keys.
