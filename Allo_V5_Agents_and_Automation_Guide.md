# Allo Innoware SmartOps V5 — multi-specialist Python automation

This release implements a bounded multi-specialist workflow in the actual Python
automation engine. It retains the Google Sheets V3/V4 schema and all the required
Allo Innoware assignment behaviors. Employees continue to edit proof once in
Task_Tracker; managers edit acknowledgement columns. The local dashboard is an
isolated training tool, not a second production operating interface.

## Architecture

```text
   GitHub Actions every 10 min OR local Python Scheduler (one only)
                               |
                        main.run_once()
                   Local lock + Sheet lease
                               |
                    One operational snapshot
                               |
                       agents.Supervisor
                           /        \
                          /          \
                       Integrity      stop on critical error
                           |
                       Recurrence (initial)
                           |
                       Acknowledgement
                           |
                       Completion / Proof
                           |
                       Recurrence (next cycle)
                           |
                       Pending Monitor
                           |
                       Approved Delivery Review
                           |
                       SLA Planner
                           |
                  Commit deterministic changes
                           |
                       Delivery Agent
                      /       |       \
         durable outbox   selective  Communication Agent
         + eligibility    dispatch   (Gemini or template)
                |              |
            Google Sheet  Gmail or RecordingMailer
                           |
                       Reporting Agent
                           |
           Run_Log AGENT_TRACE + aggregate JSON
```

Each agent has a narrow purpose, shared workflow state and deterministic ordering.
The nine rule-based specialists are actual Python workers; the communication
specialist is the sole AI-capable worker. There is no LLM-controlled routing,
autonomous tool selection or agent delegation. This distinction is intentional:
the assignment needs predictable business decisions. AI is optional and used
only for communication wording.

## 10 specialist roles

| Agent | Python implementation | Actual responsibility |
|---|---|---|
| Integrity Agent | agents/specialists.py | Validate master/cycles/ledger/routing, reconcile confirmed alert flags, reject critical errors before data changes and dispatch. |
| Recurrence Agent | agents/specialists.py + cycles.py | Create due cycle before proof processing and next anchored cycle after completion. |
| Acknowledgement Agent | agents/specialists.py + completion.py | Stamp review by assigned manager only after manager/leadership alert. |
| Completion Agent | agents/specialists.py + completion.py | Validate ticket or checkbox, optional Drive link, prevent duplicate proof completion, snapshot proof and timestamp. |
| Pending Monitor Agent | agents/specialists.py + cycles.py | Refresh Pending/Overdue/Scheduled/Escalated status and overdue age. |
| Delivery Review Agent | agents/specialists.py + delivery_review.py | Apply explicit owner-approved commands once, with evidence. |
| SLA Planner Agent | agents/specialists.py + sla.py / alerts.py | Decide stage and recipient grouping, create deterministic plan, prioritize leadership. |
| Communication Agent | agents/communication.py + ai_writer.py | Generate email wording from isolated context; validate response, fallback to template. |
| Delivery Agent | agents/specialists.py + alerts.py / mailer.py | Consume planner's actual groups, recheck eligibility, reserve/outbox, track attempts, deliver. |
| Reporting Agent | agents/specialists.py | Publish aggregate pending, overdue, escalation, completion and delivery metrics; no mail decisions. |

The planner groups are consumed by delivery rather than recomputed. Eligibility
is still revalidated immediately before sending. Communication runs **inside**
delivery after stage and routing are selected, and can return only a rendered
subject/body and a source indicator. The trace records its aggregate outcomes
inside that delivery stage.

### AI writing profiles

Five different prompt objectives are selected deterministically from alert kind:

- Employee reminder writer — friendly and action-oriented.
- Manager pending report writer — neutral list of unresolved employees/tasks.
- Manager acknowledgement follow-up writer — review request, not closure.
- Leadership briefing writer — factual, non-blaming escalation wording.
- Weekly operations digest writer — summarize listed unresolved items.

Gemini receives no tracker row links, ticket IDs, recipient emails or writable
repository. REDACTED mode substitutes employee/task aliases. Response validation
requires JSON subject/body, expected task and employee labels, rejects links,
email addresses and novel numeric tokens, and appends a deterministic table of
verified facts. These checks are defense in depth, not a semantic guarantee of
all factual claims. A failed/invalid/disabled AI request uses a local template.
The REST request uses a configured 10-second requests timeout and no model retry;
that timeout bounds connection/read waits, not an absolute wall-clock deadline.

## Quick run — Windows / VS Code

Extract the ZIP and open the folder in VS Code. If Python 3.11 is installed:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe automation.py --agents
.\.venv\Scripts\python.exe automation.py --demo
.\.venv\Scripts\python.exe -m unittest discover -v
.\.venv\Scripts\python.exe -m pytest -q
```

The offline replay needs no API credentials, and uses standard-library logic
plus system timezone data (tzdata package on Windows). The live adapters and
optional pytest runner require the dependencies in requirements.txt.

### What the automated replay does

It starts at 08:50 IST on a fixed dummy Monday (14 December 2026) and runs the
actual supervisor every simulated 10 minutes until 17:00 IST the following day.

| Simulated clock | Event |
|---|---|
| Mon 08:50 | Create four cycles (daily, 7, 15, 30 days). |
| Mon 09:00 | Four separately consolidated employee reminders. |
| Mon 10:00 | Simulate ticket entry for 7-day task; record completion and create +7-day cycle. |
| Mon 12:00 | Simulate WhatsApp checkbox proof; schedule next daily working-day cycle. |
| Mon 17:00 | One manager digest contains both unresolved portal cycles. |
| Mon 17:10 | Simulate manager acknowledges one portal task. |
| Tue 05:00 | One nudge for only the unacknowledged portal task. |
| Tue 09:00 | Next daily cycle reminder. |
| Tue 17:00 | One leadership digest groups both still-unresolved portal tasks. |
| Same time repeated 5x | Assert cycle, alert, completion and message counts unchanged. |

194 virtual scheduled ticks, five repeat ticks, eight recorded simulated email
digests, six cycles, two completed cycles. No real SMTP, Google Sheets or Gemini
requests are made. The dummy human inputs are explicitly scripted for test
purposes. The replay writes evidence/V5_Agent_Replay.json; the supplied CSV lists
checkpoint agent traces.

### Launch agent monitor

```powershell
.\.venv\Scripts\python.exe dashboard.py
```

Open http://127.0.0.1:8765. Select Agent monitor. Advance the sandbox clock,
enter dummy proof, inspect each specialist's outcome and metrics, and export the
trace. The other tabs retain the task tracker, manager workload, simulated
outbox, owner review and audit logs. Local SQLite retains state. Reset only clears
the local sandbox; no real Sheet is changed.

### Run live automation

Follow SETUP.md first. It provides the Google Cloud project, Sheets/Drive API,
service account, spreadsheet editor permissions, SMTP app password, Gemini key,
GitHub secrets and safe test/production configuration. Do not paste keys in chat.
The V5 schema is compatible with a properly initialized V3 or V4 spreadsheet.

Read-only preview (explicit Google connection; no write or mail):

```powershell
.\.venv\Scripts\python.exe doctor.py --live
.\.venv\Scripts\python.exe automation.py --live --dry-run --output reports/agent-preview.json
```

One controlled run:

```powershell
.\.venv\Scripts\python.exe automation.py --live --once --output reports/agent-trace.json
```

Alternative original command:

```powershell
.\.venv\Scripts\python.exe main.py --once
```

Continuous local Python worker (when GitHub scheduler is paused):

```powershell
.\.venv\Scripts\python.exe automation.py --live --watch --interval-seconds 600 --output reports/agent-trace.json
```

Use Ctrl+C to stop gracefully after the active iteration. To test three real
read/write ticks use --max-runs 3, only against a configured test Sheet.
**Never run local watch and GitHub Actions simultaneously against the same Sheet.**
The local process holds an exclusive file lock for its life. The Sheet lease is
advisory, not atomic multi-host locking. On an overrun the worker skips elapsed
slots and resumes its original monotonic cadence, without overlapping jobs or
burst retries. On an iteration exception it records the error type and resumes
the next scheduled slot; durable Sheet state and the outbox ensure idempotence.
The local JSON trace is atomically replaced with the latest successful aggregate
run, not a history of every run. Run_Log is the authoritative history.

The hosted workflow still uses cron every 10 minutes and repo-level concurrency;
it invokes the same automation.py --live --once with the sanitized aggregate
trace artifact. Actual GitHub schedule jitter is possible. Daily reminder/alert
times are Asia/Kolkata; same-day portal manager alert 17:00, daily alert 19:00,
manager nudge +12 h, leadership escalation +24 h. Completion cancels subsequent
alerts, acknowledgement alone does not. The engine respects working days/holidays.

## Agent trace format

Each stage records agent name, phase, mode, outcome, duration, aggregate counters
and (for skipped stages) a reason. No proof values, employee names, recipient
addresses or email content occur in the aggregate agent trace. The protected
Run_Log Events field includes a prefixed AGENT_TRACE JSON value alongside the
existing operational events; it is a private Sheet log. The separate worker JSON
contains aggregate data only.

## Verification

- **106 standard-library unittest tests passed** on Python 3.12 in this workspace.
  Includes the 84 existing tests and 22 new V5 tests. Converted the prior
  pytest-only V4 fixtures to unittest-compatible tests without removing cases;
  pytest can still collect all tests when installed.
- **8/8 original assignment + 5/5 V3 lab + 6/6 V4 lab** passed again, plus the
  V5 end-to-end scheduled replay. The new replay is a single integrated test
  across 194 ten-minute virtual ticks and five repeats.
- Verified JS syntax, local HTTP guard/asset tests and SQLite persistence.
- This execution environment did not have pytest, gspread, requests or Gemini/SMTP
  credentials. Network setup could not install those dependencies here. The
  optional pytest runner and actual live Google/Gmail/Gemini integration remain
  to be verified on your installation; CI is configured for Python 3.11 and
  installs all dependencies. Mocked Gemini writer behavior is tested offline.
- Chromium/browser rendering remains unverified locally; ui_smoke.py now also
  exercises Agent monitor when a working Playwright browser is installed.
- Real Sheets formula/protection rendering, actual employee identity (assigned
  person vs Google login), SMTP acceptance, and Google Drive proof link contents
  are not verified by the prototype. Checkbox is a self-attestation; optional
  Drive link validation checks its format, not the screenshot's contents.
- No Google Sheet has been created, shared with HR or connected to live services
  in this release. No real email was sent. Use the setup and submission checklist
  and share the actual validated submission sheet as Editor with hr.ops.allo@gmail.com.
- Known SMTP issue: acceptance response can be lost. Prefer MANUAL_REVIEW policy
  for production. The rubric-compatible RETRY_ONCE policy can result in a
  labeled duplicate when the original SMTP delivery actually succeeded. Existing
  per-cycle flags/ledger protect ordinary reruns; the Sheet lease is not cross-host
  compare-and-swap.

## Key files

- agents/contracts.py, agents/specialists.py, agents/communication.py,
  agents/supervisor.py — actual multi-specialist Python pipeline.
- automation.py, scheduler.py, agent_replay.py — Python scheduling and offline
  hands-off replay.
- main.py — preserves original CLI and delegates to Supervisor.
- tests/test_v5.py — agent boundaries and scheduler tests.
- dashboard/ — sandbox agent monitor; simulator.py returns actual run trace.
- README.md, SETUP.md, V4_FEATURES.md — prior task/business documentation.
