# Build acceptance and self-review

| Phase | Acceptance result |
|---|---|
| 1. Models, config, Sheets, setup | Generated valid-shaped batch request contract for all twelve tabs, protections, formulas, filters and initial data. Mock checked; actual Google UI pending credentials. |
| 2. Recurrence + completion | Scenarios 1–3 passed, plus holidays, month end, anchored cadence, no backlog flood and ticket policies. |
| 3. SLA, alerts, transport | Scenarios 4–7 passed with mock mail; dry-run leaves state unchanged. |
| 4. Gemini fallback | Forced malformed AI response uses template; well-formed body keeps deterministic facts. |
| 5. Lease and idempotency | Five ordinary reruns stable; simulated uncertain send produces one labelled recovery and one SENT ledger row, two possible deliveries. |
| 6. Workflow, demo, docs | GitHub cron, per-scenario evidence, commands, evaluator checklist and live-sandbox harness included. Actual external integration still needs credentials. |

## Review checklist

- **Duplicate cycles:** Task_ID and Cycle_ID uniqueness validated. Pure generation chooses one anchored cycle, no catch-up flood. Completion stamps terminal state.
- **Duplicate email:** membership by cycle/stage and digest key, ledger reservation before SMTP, SENT and flags atomic, bounded attempts, one labelled uncertain recovery. Cancelled and failed ledger memberships are retained. A post-DATA failure can duplicate once; there is no distributed SMTP/Sheets transaction.
- **Timezone:** aware ISO stamps, IST business calendar and holiday calculations, elapsed thresholds roll to next allowed morning, real-clock lease independent from override, no naive injected clock accepted.
- **Columns:** header-name mapping for reads and commits, no employee-owned fields overwritten, append aligns actual reordered headers, raw string values avoid formula injection. Setup formulas use physical tracker columns; check formulas if rearranging columns.
- **Quota:** batch-load core tabs; one extra Config read for lease TTL; bounded 429 backoff, batch writes for operational state and durable outbox stages, lock checks require extra small reads. No blind replay of uncertain write. At large scale use a database and durable job queue.
- **Concurrency:** local O_EXCL and GitHub group; sheet advisory lease read/write/verify and TTL. Sheets lacks CAS, so independent concurrent schedulers are prohibited. Run_Log grows intentionally.
- **SLA precision:** on-time calculation includes due clock; actual acknowledgement editor is inferred; highest overdue stage wins; acknowledgement never equals completion. Polling and human edits can race.
- **Secrets:** key and passwords external; test mode reroutes; live requires explicit opt-in and rejects example addresses. AI only receives minimal contextual labels. 
- **Known remaining:** no live Google rendering, SMTP receipt or Gemini key tested in packaging; Python 3.11 target must be verified on deployment (offline runtime 3.12). Optional WhatsApp API and Flask link are not included. Live sandbox must be checked on a fresh dummy-only Sheet with scheduler paused.

## V3 additions verified
- 22 additional tests plus 29 baseline tests = 51 passing tests. The five advanced demo cases verify owner-held uncertainty, confirmation without resend, approved extra retry, priority/budget and redacted context/dry preview.
- Added duplicate cycle-stage membership validation; changed assignment/current routing and test/live/transport mismatch block old reservations.
- Alert_Log tracks failure class and owner-review metadata. Safe rejects may be RETRY_READY. Uncertain outcomes may be REVIEW_REQUIRED. Failed/cancelled rows remain dedup barriers.
- Six-attempt default run budget and 240-second soft dispatch deadline defer rather than delete work. In-flight call durations and API latency mean this is not a hard timeout.
- A fresh V3 sheet is required; existing V2 rows are not migrated automatically. Actual Google API authentication, formula rendering/protection and SMTP/Gemini delivery require external credentials and remain unverified in this environment.

## V4 self-review

Verified 84 total pytest checks, 8/8 rubric cases, 5/5 V3 lab and 6/6 V4 lab. The 33 V4 checks include forecasting, audit, CSV escaping, policy budget bounds, persistence, revision conflicts, fault recovery and local HTTP protection. Verified JS syntax and static asset routes; Chromium executable unavailable, so visual and browser interaction checks remain unverified. Production Sheet schema stays V3-compatible. No real Sheets/Gmail/Gemini access was granted. The reporting module is intentionally read-only, not an auto-repair engine. Local SQLite is a sandbox and not a new production datastore. Human review/SMTP ambiguity and advisory lease limitations remain as documented.

## V5 verification
106 standard-library unittest checks passed, including the 84 retained checks
(converted pytest-only fixtures to unittest-compatible methods), 22 new V5 checks,
all 19 earlier scenario demonstrations and the 194-tick integrated V5 replay with
five duplicate-check reruns. Python 3.12 available; project targets Python 3.11.
Pytest and live dependency installation unavailable here, so no local pytest or
live service verification claimed. Mock Gemini output exercised with the actual
rendering path. Node syntax and static HTTP assets verified; browser runtime not
available. Gemini is communication-only and cannot choose recipients, deadlines
or actions. The Python watch mode and hosted cron must never run concurrently
against one Sheet. No actual external emails or Sheet creation/share.
