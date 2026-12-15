# Allo Innoware | SmartOps V5 — multi-specialist Python automation
## V5: actual agent orchestration + Python automation

- Ten bounded Python specialist agents executed by the production Supervisor; only Communication Agent can use Gemini. Five alert-specific AI wording profiles, strict role separation and template fallback.
- Python fixed-rate scheduler: `python automation.py --live --watch --interval-seconds 600` (use instead of, not concurrently with, GitHub Actions).
- Safe default: `python automation.py --demo` runs the actual supervisor on 194 virtual ten-minute ticks and five reruns, with dummy proof/acknowledgement inputs and recorded simulated mail.
- Agent monitor in local dashboard, aggregate JSON traces, protected Run_Log telemetry and GitHub CI evidence.
- 106 unittest tests passed in the available environment (including all 84 inherited tests); pytest-compatible suite, optional dependencies unavailable locally.
- Same Google Sheet schema as V3/V4. Real Sheets, SMTP, Gemini and browser rendering remain unverified.

See [V5_AGENTS_AND_AUTOMATION.md](V5_AGENTS_AND_AUTOMATION.md) for architecture, exact runnable commands, evidence and limits.

## What's new in V4

- **Read-only operational intelligence:** SLA forecasts, risk queue, employee performance, proof and alert ledger reconciliation (insights.py).
- **Report exports:** private HTML, JSON, and CSV files, with CSV formula-injection and HTML escaping (reporting.py).
- **Interactive offline training dashboard:** desktop/mobile-friendly local HTML/CSS/JS, SQLite state, revision checks, fixed IST simulation clock, actual production Python rules and a recording mailer. No credentials needed (dashboard.py).
- **Preflight integrity:** doctor blocks critical ledger/tracker inconsistencies while returning only aggregate finding counts.
- **CI:** dedicated offline Python 3.11 CI workflow, browser smoke test, six advanced V4 scenarios; **84 pytest tests** and **19 scripted scenarios** passing offline.
- **Schema compatibility:** V4 adds no Sheet columns/tabs. Reuse a valid V3 Sheet; V2 still needs a new blank Sheet.

Quick start from PowerShell: `py -3.11 -m venv .venv`, `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`, then `.\.venv\Scripts\python.exe dashboard.py`. Open http://127.0.0.1:8765.

See [V4_FEATURES.md](V4_FEATURES.md) for the complete upgrade guide, training walkthrough, report definitions and verification limits. The dashboard is a sandbox, not a replacement for Google Sheets. Browser runtime was unavailable during local verification; the optional browser smoke test is supplied.

## V3 features retained

- **Agent_Health:** heartbeat, last run outcome/duration, active outbox, pending owner reviews, AI/template counts, and direct ledger links.
- **Delivery_Review:** approve CONFIRM_SENT, RETRY_ONCE or CANCEL with evidence. One command ID applied once. Review is disabled by default and cannot be triggered by Gemini.
- **Controlled delivery:** leadership first; maximum six SMTP attempts/run by default and a four-minute **soft** dispatch deadline. Work not sent is deferred, not discarded.
- **Recovery policy:** RETRY_ONCE preserves the original assignment; MANUAL_REVIEW avoids an automatic uncertain resend. Explicit owner retry is a single additional attempt even if the normal attempt limit was exhausted.
- **Privacy:** optional REDACTED AI context; no Sheet links or cycle IDs sent to Gemini in either mode.
- **Safety:** optional exact-domain allowlist, production test-history rejection, ledger validation, routing revalidation, and transport separation.
- **Deployment diagnostics:** doctor.py (read-only) and local HTML dry-run email preview.
- **V3 baseline:** 51 regression tests, original eight rubric cases plus five advanced lab cases; all use synthetic data and simulated transport. See evidence/.

Windows demo shortcut: run `.\START_DEMO.ps1` from PowerShell (without weakening execution policy; individual Python commands are also documented).

V4 retains the V3 schema. Use a NEW blank spreadsheet and setup_sheet.py when starting from V2 or earlier; an already initialized V3 schema can be reused. Retain historical sheets as evidence. There is no destructive automatic migration.

## Project structure

```text
allo-operations-agent-v5/
├── agents/            # Bounded specialist workers and supervisor
├── automation.py      # Safe demo or live local scheduler
├── scheduler.py       # Fixed-rate non-overlapping Python run loop
├── agent_replay.py    # Hands-off virtual scheduled replay
├── V5_AGENTS_AND_AUTOMATION.md
├── insights.py        # Forecasts, KPI and audit reconciliation
├── reporting.py       # Read-only export of HTML, JSON and CSV
├── simulator.py       # SQLite-backed training state
├── dashboard.py       # Loopback-only localhost server
├── dashboard/         # HTML, CSS and JavaScript
├── v4_demo.py         # Advanced V4 evidence
├── ui_smoke.py        # Optional Playwright browser validation
├── V4_FEATURES.md     # V4 setup, design and demonstration
├── main.py            # Orchestrator + dry-run
├── config.py          # Validated Config + timezone-aware clock
├── models.py          # Task, Cycle, AlertRecord dataclasses
├── schema.py          # All headers, defaults, descriptions
├── sheets.py          # Header-mapped Google API and in-memory adapter
├── setup_sheet.py     # Twelve tabs, dummy rows, UI, validations, protections
├── cycles.py          # Pure recurrence and monotonic state calculations
├── completion.py      # Proof validation, stamps, duplicate-ticket policy
├── sla.py             # Pure deadline and priority calculations
├── alerts.py          # Digest grouping and persistent two-phase outbox
├── ai_writer.py       # JSON-validated wording, HTML/text, fallback
├── mailer.py          # Gmail SMTP and recording transport
├── locks.py           # Local file lock + advisory sheet lease
├── scenarios.py       # Eight executable rubric scenarios
├── demo.py            # Scenario runner and Test_Log publisher
├── live_demo.py       # Optional actual Sheet sandbox readback
├── delivery_review.py # Owner-approved outbox reconciliation
├── safety.py          # Ledger and production routing checks
├── health.py          # Operational health metrics
├── doctor.py          # Read-only readiness check
├── preview.py         # Offline HTML email preview
├── advanced_demo.py   # V3 operations lab
├── tests/test_agent.py
├── tests/test_v3.py
├── evidence/          # Test CSV, individual scenario JSON, console logs
├── .github/workflows/run.yml
├── requirements.txt
├── .env.example
├── .gitignore
├── SETUP.md
├── EVALUATOR_GUIDE.md
├── SELF_REVIEW.md
└── README.md
```

## Problem and design principle

Employees A–D have recurring daily, 7-, 15-, and 30-day operational tasks. They enter proof once in a single shared Google Sheet. Managers get consolidated overdue reports, acknowledge items, and leadership sees unresolved work.

**AI writes communication; deterministic rules handle scheduling and escalation for reliability.** Gemini is optional; no decision depends on it.

```text
Employee / Manager (Google Sheets only)
           |  proof, checkbox, manager acknowledgement
           v
Task_Tracker <----- Task_Master + Config
           ^
           | batch read / specific cell writes
           v
Python 3.11: cycles -> completion -> SLA -> digest planner
           |                         |
           |                         v
           |                 Gemini wording only
           |                 or deterministic template
           |                         |
           v                         v
      Run_Log                 Alert_Log PENDING
                                      |
                                 Gmail SMTP
                                      |
                         atomic SENT + cycle flags
                                      |
                                dashboards
              GitHub Actions cron */10 (IST rules)
```

## Sheet map

| Tab | Purpose |
|---|---|
| Task_Master | Admin task identity, emails, due time, interval, per-task regex, activation, notes |
| Task_Tracker | One row per cycle, only operating location; proof, stamps, status, manager acknowledgement |
| My_Tasks | Employee dropdown, FILTER of open rows and direct links |
| Manager_Dashboard | Formula KPIs, counts per employee, oldest overdue, open unacknowledged items, timing audit |
| Config | Email/SLA/calendar/AI/delivery/safety settings and descriptions |
| Alert_Log | Grouped outbox, dedup key, status, attempts, actual/logical recipient, text/HTML, transport |
| Run_Log | Append-only run audit, state changes, errors and skipped recurrence periods |
| Test_Log | Eight acceptance test records |
| SLA_Design | Config-linked timing table and reasoning |
| Lock | Advisory expiring lease; actual system clock, never test clock |
| Delivery_Review | Owner-only journal of approved confirm/retry/cancel commands |
| Agent_Health | Formula-driven heartbeat, outbox queue, attempt budgets and operational exceptions |

Default dummy tasks are Daily Operations Update (Employee A, checkbox, 18:30); Portal Task A (B, 7 days, 16:30); Portal Task B (C, 15 days, 16:30); Portal Task C (D, 30 days, 16:30). Three additionally seeded sample rows illustrate overdue, escalated and acknowledged states. Their historical flags are synthetic; the rows do not claim a real delivery. Email is disabled and all addresses are dummy by default. Use --clean for a clean four-task sandbox.

### Employee workflow

1. Select your name on My_Tasks; the view shows Pending, Overdue and Escalated (still actionable) items. Click the tracker row link. Alternatively, open Data → Filter views → your saved employee view. The shared dropdown is a shared cell: simultaneous users may prefer independent filter views.
2. Enter Ticket_ID_or_Link for portal tasks. Example OPS-12345 or 123456. Invalid inputs produce Proof_Valid=N and a validation message; alerts continue. A duplicate ticket for the same task is WARN by default (completes with warning); change Duplicate_Ticket_Policy to REJECT to keep the cycle open.
3. For the daily WhatsApp task, post the update in the group and tick Done in the same row. Optionally paste a message link/note in Remarks. The checkbox is the minimum-effort, auditable self-report; the engine does not verify actual WhatsApp delivery.
4. The next run stamps Completed_By (assigned person), Completed_At (observed timestamp), proof snapshot, Days_Late, delay hours and On_Time. It immediately makes the next cycle available. There is no second proof-entry form.

Optional stricter daily method: set Require_Daily_Drive_Link=Y; attach a screenshot to Drive and paste its HTTPS Drive/Docs URL in Remarks. Link syntax is validated, not the file content. Future option: an authorized WhatsApp Business API webhook with explicit consent and identity mapping; not implemented.

### Manager workflow

Inspect Manager_Dashboard, click a tracker link or open Task_Tracker, review the exact cycle, tick Manager_Acknowledged and optionally enter Manager_Note. The next polling run stamps the assigned manager email and acknowledgement time. Acknowledgement does not resolve a task. The manager dashboard shows completion and acknowledgement independently, completed-without-ack counts, hours to acknowledgement and resolution after confirmed initial alert. A late-start highest-stage alert may have no initial alert timestamp; the corresponding timing cells remain blank. Dashboard is formula-only; all editing happens in the tracker. A one-click signed acknowledgement endpoint is optional and omitted to preserve the single-interface design.

### Protection

The sheet owner can edit all tabs. Task_Tracker protects everything except the three employee input columns and the two separately protected manager input columns. Pass real manager addresses with --manager-editor after sharing them as Editor. My_Tasks leaves only its selector editable. Employees can see other rows and technically modify other employees' input cells; this shared-team prototype is not a per-user confidentiality boundary. Add per-row protections for actual employees or use an authenticated front end for sensitive workflows. Saved filters are not access control. Google version history provides a secondary human audit, not reliable per-cell service-account identity.

## State machine

```text
Scheduled --> Pending --> Overdue --> Escalated
       \          \         \          \
        +----------+---------+-----------> Completed (terminal)
                                          |
                                create next cycle
```

Due dates use IST. Scheduled becomes Pending on the due date and Overdue strictly after due time. Completion may occur in any state with valid proof. Status never moves backward, even if a test clock changes. Completed_At and proof snapshots are never overwritten, nor are flags cleared. On-time is based on exact due datetime, not just calendar date.

Recurrence is anchored to the previous nominal cadence date, never completion time. Daily Working_Days_Only=Y skips configured weekdays and holiday dates. Non-daily dates stay on their nominal cadence by default; Roll_Portal_Due_Date=Y moves the effective date to the next working day without changing the nominal Cadence_Date. Only the most recent due period is created after downtime; no flood of backfill rows. If an old unresolved cycle exists, close it first; then the engine advances to the most recent anchored cycle or one future cycle. Skipped periods are logged in Run_Log. A late completion records Days_Late and exact delay hours. One future cycle per task is generated under normal engine operation.

## SLA timing and rationale

| Stage | Default IST time | Condition and purpose |
|---|---|---|
| Employee reminder | 09:00 on due day | Pending; time to act |
| Manager alert | 17:00 portal / 19:00 daily | Open and past task due time, same-day intervention |
| Manager nudge | First alert +12 elapsed hours | Still open, no acknowledgement; fair follow-up |
| Leadership escalation | First alert +24 elapsed hours | Still incomplete even if acknowledged; visibility |
| Weekly digest | Monday at 09:00 | Older unresolved escalations, one weekly digest per recipient/chunk |
| Completion | Any valid proof | Stop all further alerts, preserve flags |

The initial alert threshold is max(due time, manager cutoff), rolled to next working morning if excluded. Follow-ups use the **confirmed initial alert timestamp** when present; otherwise planned initial cutoff is the anchor. Late-start after multiple thresholds sends only the highest stage, rather than three alerts at once. If first seen past +24h, leadership is contacted directly; past +12h with no acknowledgement may send only the nudge. Status becomes Escalated after confirmed escalation. Completed without acknowledgement is visible in dashboard but never escalates.

Working days/holidays suppress all delivery. Thresholds occurring on an off day roll to the next working morning; if multiple become eligible together, the highest wins. 12 and 24 are elapsed hours (not a guaranteed business-day ceiling across weekends, closures or service outages). Consolidation occurs by kind, recipient and current batch; Max_Items_Per_Email splits unusually large digests. A later independently eligible task may add a new digest; **each cycle/type is deduplicated**. Weekly digests use an ISO week bucket and do not repeat individual escalation alerts.

## Reliable delivery and audit

```text
Plan -> durable PENDING row with Dedup_Key
             |
       attempt persisted
             |
          SMTP DATA
             |
     atomic SENT + flags
```

Dedup_Key = type | logical recipient | sorted cycle IDs | date/week bucket. Membership check also prevents overlapping grouped digests for the same cycle/type. SENT is terminal. A safe pre-DATA/explicit SMTP rejection can retry up to Max_Send_Attempts=3, subject to the per-run budget. Safe retries deferred by budget remain RETRY_READY. Failed alerts leave flags unset, record error and do not auto-create duplicate reservations; higher severity stages can still proceed. With Recovery_Policy=RETRY_ONCE, an uncertain PENDING record can be recovered once after Pending_Recovery_Minutes=15, subject labelled (re-sent), only if still eligible. If Recovery_Policy=MANUAL_REVIEW, the system holds it as REVIEW_REQUIRED instead. After one recovery, any remaining uncertainty is held. Unknown outcomes are preserved for review even if eligibility changes. If it is no longer eligible because proof was completed, acknowledgement was recorded, or escalation threshold superseded it, a reservation known not to have delivered is cancelled; an already-uncertain reservation is held for reconciliation. Recovery count and attempts are bounded. **SMTP + Sheets cannot be exactly-once**: a crash after SMTP acceptance but before SENT can cause one duplicate labelled resend. The offline crash scenario deliberately demonstrates two accepted copies but one SENT ledger record; ordinary repeated polls send nothing extra. Alert_Log records logical and actual recipient, text/HTML, source, status and Transport=SIMULATED or SMTP. Flags are set only after recorded acceptance. Never manually clear flags to resend.

Local file lock prevents concurrent runs on one computer. GitHub repository concurrency serializes hosted runs. Lock tab adds an expiring advisory lease, verifies ownership before writes and SMTP, refreshes near expiry, releases in finally, and can take over an expired lease. Google Sheets does not provide atomic compare-and-set for arbitrary concurrent lease writers: do not use multiple independent schedulers or run live demo while Actions is active. For strong distributed locking use a transactional database. Run_Log grows by one record per non-dry run intentionally, while operational rows and SENT counts remain unchanged on repeated runs.

## Owner delivery reconciliation

Set Config Manual_Review_Enabled=Y only for authorized review. Open Agent_Health, follow a delivery link and check Gmail Sent (matching recipient, message ID and timestamp). The Sheet owner enters a unique Command_ID (e.g. REV-001), Alert_ID, Action, a non-sensitive 12–500 character Evidence statement, and ticks Approved. The next run consumes the command once, producing Result, Processed_At and Message. Only FAILED and REVIEW_REQUIRED alerts are eligible.

| Action | Effect |
|---|---|
| CONFIRM_SENT | Only on uncertain attempted delivery with exact recorded subset; record owner attestation as SENT with prior attempt timestamp, stamp missing flags, never reopen completed tasks. No new mail. |
| RETRY_ONCE | Allocate one owner-approved additional send. Actual recipient, transport, test mode, current stage and cycle eligibility are checked again. Subject ends (review retry). If it becomes unsafe, hold/cancel instead. |
| CANCEL | Terminal owner cancellation, does not erase previous attempt evidence or recall delivered mail. |

Do not approve a retry unless the original receipt has been checked or the owner accepts duplicate risk. A duplicate Command_ID or repeat extra retry is rejected. Only the owner/service account can enter review commands (other employee inputs remain separate); owner attestation cannot be authenticated to a particular actual person through Sheets polling. Do not edit completed command rows. Use new IDs for corrected rejected commands. Review approval is not a cryptographic audit signature.

New Config values: Recovery_Policy, Manual_Review_Enabled, Max_Delivery_Attempts_Per_Run, Run_Time_Budget_Seconds, Allowed_Recipient_Domains, Health_Heartbeat_Minutes and AI_Context_Mode. Disable Email_Enabled immediately to pause dispatch. Changing Manual_Review_Enabled back to N pauses already-approved manual retry sends.

A routing change invalidates stored recipient scope. The engine intentionally won't reroute the same reserved cycle-stage automatically. Inspect history and handle the case manually; the next valid escalation stage can still proceed. No queue item is auto-deleted. Time budget is checked before dispatch/attempts, but cannot interrupt an already-running external call.

## AI and safety boundaries

Gemini receives minimal names, task titles, dates, status and hour counts; no spreadsheet URLs or cycle IDs are sent. In REDACTED mode it receives aliases instead of names/titles; Python restores labels locally. This reduces exposed identifiers, but is not a guarantee of anonymity.  No employee emails, proof ticket values, notes, secrets or decision-making tools are sent. REST JSON wording is validated for exact subject/body shape, subject under 80 chars, non-empty body, length, and every task and employee name. The request uses the configured model, 10-second connect/read timeout, two bounded attempts via tenacity (not an overall 10-second wall-clock guarantee). Fallback is plain deterministic template. HTML is escaped. Verified per-cycle details and direct links are appended by Python regardless of AI. Use AI only with company approval for external processing of task names; leave AI_Enabled=N or omit API key for template-only behavior.

The API responses are text only, not instructions. AI cannot choose recipients, state, timing, flags or links. It can still produce imperfect wording; the deterministic table is the authoritative evidence.

## Run and test

See SETUP.md for credentials and exact commands.

```powershell
python -m pytest -q
python demo.py --all
python advanced_demo.py
python doctor.py --offline
python demo.py --scenario 4
python main.py --dry-run --preview-html preview.html
python doctor.py --live --output readiness.json
python main.py --once
```

The offline demo uses a mock sheet and recording transport, fast-forwarding Test_Now_Override. Each scenario is isolated and produces evidence/scenario_N.json and Test_Log.csv. Tests are standard library unittest test cases also collected by pytest. `python -m unittest discover -v` works without installing pytest. To publish the simulated Test_Log, use `python demo.py --all --publish-test-log`.

To exercise **actual Google Sheet read/write** safely on a disposable dummy sheet, use `python demo.py --all --live-sandbox`. This creates namespaced tasks, temporarily sets Config test clock/settings, deactivates other demo tasks during each scenario, uses the real engine and actual Google reads, labels all mail SIMULATED, writes readback test results and restores previous config/activation on normal cleanup. It never sends Gmail or calls Gemini. Keep Actions paused; after an abnormal exit restore Email_Enabled=N, Test_Mode=Y, clear Test_Now_Override and inspect active QA tasks. Re-running creates additional namespaced evidence, not duplicate keys; use a fresh sandbox for clean submission screenshots.

There is no claim of actual Gmail receipt from the offline or recording-transport demo. For live email proof use a separate dedicated sandbox with real test inbox and follow SETUP.md. Verify Alert_Log Transport=SMTP and message received. No account keys or actual live spreadsheet are bundled.

## Known limitations and future improvements

- Polling is normally up to 10 minutes plus scheduler/API delay. GitHub cron is best-effort and can drift or be skipped. Exact wall-clock email delivery is not guaranteed.
- No real account authentication was available when packaging; actual Sheet rendering, protections, email/Gemini services need credentialed integration validation. Provided tests check the API request contract, not a live Google response.
- Sheets has no transaction spanning human edits and SMTP. Completion entered after the snapshot may be processed next run; a same-run email can already have been sent. Engine only writes protected fields; don't reorder/delete base rows during processing. Header mapping handles column reorder within the defined header set; formula rendering must be checked after layout changes.
- A service account cannot reliably identify the human who entered the proof. Assigned person/manager is stamped. Ticket and checkbox prove an assertion, not portal or WhatsApp verification.
- Agent_Health measures heartbeat from the last finished run and flags stale/failed/review states. This is Sheet-based observability, not an independent hosted uptime service. The outbox and Run_Log grow over time; archive/copy old history under an approved policy rather than deleting active ledger rows. This prototype is for four people. Read batches and atomic per-digest commits limit quotas; per-delivery durability and lease checks require multiple small writes/reads.
- Config is read before lease acquisition to know TTL and again under lease; other core tabs are read together. 429 rejection is retried with bounded backoff; ambiguous API write errors are not blindly retried. The lock has real wall-clock expiry independent of simulated time.
- HTML/text emails, the test-mode reroute, explicit production opt-in, and weekly digest are implemented. Flask acknowledgement endpoint and WhatsApp webhook are optional future improvements.

See SELF_REVIEW.md for phase acceptance and the detailed engineering review.
