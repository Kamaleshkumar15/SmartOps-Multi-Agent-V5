# Allo Innoware — Evaluator Guide (8 checks, approximately 10 minutes)

**Prerequisite:** Open the shared sandbox Google Sheet as Editor. The candidate must have completed setup, enabled the service account, and published Test_Log. If fresh, ask the candidate to run `python demo.py --all --live-sandbox` (real sheet readback, simulated mail) or `python demo.py --all --publish-test-log` (offline simulation). For actual email delivery verify a separately configured test inbox.

| Step | Where to look / action | Expected result |
|---:|---|---|
| 1 | Test_Log #1 and Task_Tracker; filter QA Portal A/B/C rows (if live sandbox was run) | 7/15/30-day old cycles Completed and next anchored dates +7/+15/+30 |
| 2 | Test_Log #2, same row in tracker | One ticket entry; Completed_By/At and proof snapshot; no duplicate proof input |
| 3 | Test_Log #3, Daily Operations Update row | Done checkbox, employee/timestamp, Saturday → Monday next cycle |
| 4 | Test_Log #4 and Alert_Log manager digest | One SENT digest covers both overdue items; transport SIMULATED vs SMTP clearly indicated |
| 5 | Test_Log #5, Manager_Dashboard and tracker | Acknowledged_By/At and separate later Completed_At |
| 6 | Test_Log #6 and Alert_Log escalation | Both unresolved acknowledged and unacknowledged items Escalated at +24h |
| 7 | SLA_Design, Config and Test_Log #7 | 09:00, 17:00/19:00, +12h, +24h and weekly digest rationale |
| 8 | Test_Log #8 / evidence/scenario_8.json | Five repeats: identical cycle/completion and SENT counts; crash test permits one labelled resend |

**Try the interface:** My_Tasks → choose employee → click Open row → fill the ticket or tick Done. Manager_Dashboard → open review link → tick Manager_Acknowledged. The candidate runs main.py or Actions for an immediate poll. Use disposable test data.

**AI boundary:** Gemini writes optional email wording only. Python chooses all dates, recipients, statuses and escalation stages. Missing AI key does not block automation.

**Important:** Offline evidence and the recording transport never constitute received-email proof. The actual Gmail test inbox and Alert_Log Transport=SMTP are the live-delivery checks. For safety, a simulated SMTP crash can result in one labelled retry; no claim of universal exactly-once SMTP.

## V3 extension checks (optional)
- Run python advanced_demo.py. Inspect evidence/V3_Operations_Lab.csv and JSON (five simulated PASS results).
- Open Agent_Health. Inspect heartbeat, run metrics and failed/uncertain records.
- In a disposable sandbox, set Recovery_Policy=MANUAL_REVIEW, Manual_Review_Enabled=Y. Use Delivery_Review only after checking the matching evidence. Confirm one command is applied once and no email is sent for CONFIRM_SENT. Do not manually invent a delivery failure or claim receipt.
- Run python doctor.py --live and python main.py --dry-run --preview-html preview.html. Both are read-only for Sheet data and do not send email or invoke Gemini.

## V4 demonstrations (optional)

Run python v4_demo.py for six extended asserted scenarios. Run python dashboard.py and open http://127.0.0.1:8765 for a persistent, isolated training environment. No real credentials are needed. Use V4_FEATURES.md for the complete walkthrough. Open evidence/v4_report/report.html for an example report; forecast and reconciliation are deterministic. For the optional UI smoke test install Playwright and Chromium then run python ui_smoke.py. Local browser rendering was not verified because the runtime was absent. Do not claim synthetic email acceptance is real delivery.

## V5 hands-off evaluation
Run python automation.py --agents to inspect the ten specialists.
Run python automation.py --demo for the 194-tick integrated replay and five repeats.
See evidence/V5_Agent_Replay.json and the V5 checkpoint CSV for actual trace data.
Dashboard Agent monitor renders the supervisor's latest aggregate agent outcomes.
Run python -m unittest discover -v for all 106 checks. The live Python scheduler
is opt-in only, with the same Sheet schema, and may not be run concurrently with
Actions against the same Sheet.
