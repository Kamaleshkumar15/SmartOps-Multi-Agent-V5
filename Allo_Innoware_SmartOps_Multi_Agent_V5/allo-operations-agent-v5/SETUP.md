# Setup & deployment — Allo Innoware V5

## 1. Install locally in VS Code

Extract the ZIP, open the allo-operations-agent-v3 folder, then run in Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m pytest -q
python demo.py --all
python advanced_demo.py
python doctor.py --offline
```

Alternatively, run `.\START_DEMO.ps1` to install dependencies, execute all tests and export evidence in one step. If execution policy blocks scripts, use the commands above.

If activation is blocked, use `& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt` and similarly invoke the interpreter directly. Do not weaken security policy. Linux/macOS: use python3.11, source .venv/bin/activate, cp .env.example .env.

## 2. Google Cloud and spreadsheet

1. Create a Google Cloud project at https://console.cloud.google.com/.
2. Enable Google Sheets API and Google Drive API in APIs & Services.
3. IAM & Admin → Service Accounts → Create. A broad project Owner role is not required to access a spreadsheet shared with the account.
4. Keys → Add key → JSON, if allowed by organization security policy. Save privately as service_account.json in the project.
5. Create a **new blank Google Sheet** (V4 retains the V3 schema, which differs from V2: never overwrite an existing V2 tracker; an existing valid V3 Sheet can be reused) at https://sheets.google.com/ with exactly one empty tab. Name it Allo Innoware Operations Tracker.
6. Copy client_email from the JSON and share Sheet with the service account as **Editor**. Share real manager with Editor if testing manager permissions. The owner remains responsible for access.
7. Copy the ID from the spreadsheet URL between /d/ and /edit into SPREADSHEET_ID in .env. Leave GOOGLE_SERVICE_ACCOUNT_JSON empty locally; use GOOGLE_SERVICE_ACCOUNT_FILE=service_account.json.
8. Run once:

```powershell
python setup_sheet.py
```

Optionally pass a real manager address (already shared): `python setup_sheet.py --manager-editor manager@your-company-domain.com`. Use `--clean` for only four original tasks. For immediate alert-window proof, use `--clean --test-window` (sets initial tasks and cutoffs around ten minutes ago, allows all weekdays, keeps Email_Enabled=N). No non-blank Sheet is overwritten.

Verify all twelve tabs, formulas and protections. My_Tasks has a shared dropdown; employees should use direct links/saved Filter Views for individual work. If employee display names change, update dropdown/filter names manually. For new manager addresses, update protected range editor permissions manually. Do not reorder or sort base rows during automation.

## 3. Safe test/demo workflow

Keep Test_Mode=Y, Email_Enabled=N. The offline demo runs without Google or Gemini credentials.

```powershell
python demo.py --all
python doctor.py --live --output readiness.json
python main.py --dry-run --preview-html notification_preview.html
python main.py --once
python demo.py --all --publish-test-log
```

Dry-run reads sheet state; optional --preview-html writes a local deterministic HTML preview (no Gemini calls). It prints hypothetical new cycles, completions and alert plans without writing rows, acquiring a lease, calling Gemini or sending email. The publish command only updates Test_Log and checks actual readback, with results labelled OFFLINE SIMULATION.

**Actual Sheet read/write demonstration:** Create a separate dummy-only spreadsheet, initialize it with --clean, pause all schedulers, confirm Test_Mode=Y and Email_Enabled=N, and run:

```powershell
python demo.py --all --live-sandbox
```

This runs eight cases using real Sheet writes/readbacks, but ALWAYS uses recording mail transport. It adds namespaced QA tasks and audit history (does not delete), restores initial config/active assignments at the end, and publishes Test_Log labelled LIVE SHEET / SIMULATED MAIL. Use --scenario 4 for one scenario only. Do not run on a production tracker. If interrupted forcibly, restore Email_Enabled=N, Test_Mode=Y, clear Test_Now_Override and deactivate QA records manually before resuming any automation. Inspect evidence/scenario_N.json; the live path includes the raw namespaced readback.

## 4. Real Gmail test inbox (separate sandbox)

Enable two-step verification and create an app password at https://myaccount.google.com/apppasswords if your organization's policy allows it. SMTP implementation uses TLS via smtp.gmail.com:465, multipart text and HTML. Set GMAIL_ADDRESS and GMAIL_APP_PASSWORD in .env. Do not put your normal account password into the project.

Set TEST_EMAIL_RECIPIENT to a mailbox you own. Keep Test_Mode=Y and set Email_Enabled=Y only in a dedicated sandbox. All mail is redirected to that inbox with [TEST] prefix. Configure current due times/cutoffs or initialize a clean --test-window sheet. Run `python main.py --once`. Look for Transport=SMTP, Send_Status=SENT in Alert_Log; verify the actual received message. If a pending row survives an ambiguous delivery, review Gmail Sent using Message-ID (Alert_ID). With RETRY_ONCE the 15-minute recovery window applies; MANUAL_REVIEW holds it for the owner. Disabling Email_Enabled pauses delivery.

When evaluating test clocks, Test_Now_Override must be an aware ISO timestamp such as 2026-12-14T17:00:00+05:30; only allowed in Test_Mode. If using an earlier historical override, seed the tracker with the same start date. Do not mix virtual-clock flags with production. For the real +12/+24 demo either wait or use an isolated virtual clock after sending an initial test email. Acknowledge via tracker, then enter proof. Never reroute to actual company addresses without approval.

## 5. Gemini API (optional)

Create the key at https://aistudio.google.com/app/apikey. Set GEMINI_API_KEY in .env and Config AI_Enabled=Y. Choose a currently supported model in Config Gemini_Model. Missing/invalid key and malformed response always use the template, logged in Generated_By. Gemini is not required. Review the external service's privacy/data policy before sending task names or employee names. No secrets or private tickets are sent to AI.

## 6. GitHub Actions

Create a private GitHub repository. Open the project root (where main.py is), check .gitignore and never commit .env or service_account.json. Push the project including .github/workflows/run.yml.

Repository → Settings → Secrets and variables → Actions → New repository secret:

| Secret | Value |
|---|---|
| GOOGLE_SERVICE_ACCOUNT_JSON | Entire key file as JSON |
| SPREADSHEET_ID | Google spreadsheet ID |
| GMAIL_ADDRESS | Authorized sender |
| GMAIL_APP_PASSWORD | SMTP app password |
| GEMINI_API_KEY | Optional Gemini key |
| TEST_EMAIL_RECIPIENT | Controlled test inbox |

Variable: ALLOW_LIVE_EMAIL=N until real deployment. The workflow uses Python 3.11, installs requirements, runs pytest, doctor.py and main.py every 10 minutes. Cron and workflow concurrency are repository-level; keep only one scheduler per Sheet. Run manually via Actions → Allo recurring task agent → Run workflow. Check output and Run_Log. A delivery/config error returns nonzero, visible as a failed run.

## 7. Production switch

Provision a **fresh** production Sheet, use --clean, replace all dummy contacts, correct task names and employee dropdown/filter labels, set real working days/holidays, and configure manager protection. Verify tests and recipient approval. Only then set Test_Mode=N, Email_Enabled=Y and ALLOW_LIVE_EMAIL=Y in the deployment environment. Test_Now_Override must be empty. AI_Enabled can remain N. Never use test flags/ledger as production history.

## 8. New production safety controls

In Config, choose Recovery_Policy=MANUAL_REVIEW for safer production uncertainty handling; default RETRY_ONCE preserves the original rubric. Keep Manual_Review_Enabled=N until the owner is ready. Add the exact approved domains to Allowed_Recipient_Domains (no wildcard); leave blank only if external email recipients are explicitly authorized. AI_Context_Mode=REDACTED replaces names/task labels with aliases before sending JSON to Gemini. Dates/status/counts remain present; this is data minimization, not full anonymity.

Open Agent_Health to inspect last-run age, queued digests, failed/uncertain state, SMTP attempt counts and links. Use Delivery_Review only after checking actual Gmail Sent. The owner enters Command_ID, Alert_ID, Action, Evidence and Approved. CONFIRM_SENT records verified owner attestation without sending; RETRY_ONCE grants one more attempt; CANCEL stops the reservation without recalling mail. For production review keep the exact same test/live mode and sender transport. Manual review input remains owner-only; other managers edit only their acknowledgement columns.

Run doctor.py --live before enabling delivery and after configuration changes. It reads the sheet and prints a diagnostic report without sending or mutating state. A ready result validates configuration/schema, not SMTP acceptance, Gemini API availability or Google UI rendering.

## 9. Submission checklist

- [ ] All eight offline scenarios pass; inspect evidence/Test_Log.csv and scenario JSON.
- [ ] Unit tests pass on your Python 3.11 environment.
- [ ] Twelve Google Sheet tabs created and checked in live UI, including exact row links and protections.
- [ ] Live sandbox eight-case run optionally published as simulated-mail readback.
- [ ] Real test-only SMTP mail received and captured (with recipient privacy protected).
- [ ] Check manager acknowledgement and dashboard calculations.
- [ ] Run engine five times; confirm stable cycles, completion stamps and SENT counts (Run_Log grows).
- [ ] Configure GitHub Actions and check manual run.
- [ ] Confirm all credentials are private and disabled/rotated as appropriate.
- [ ] Share the verified submission Google Sheet with **hr.ops.allo@gmail.com** as Editor after confirming the recipient.
- [ ] Include sheet URL, private source access or ZIP, README, SETUP, evaluator guide, test evidence, portfolio and contact details.

No spreadsheet was shared and no real email was sent during offline package creation. Do not represent simulated evidence as actual receipt.

Official references: https://docs.gspread.org/en/latest/oauth2.html ; https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/batchUpdate ; https://support.google.com/accounts/answer/185833 ; https://ai.google.dev/gemini-api/docs ; https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax .

## 10. V4 training dashboard and private reports

Before configuring any credentials, run `python dashboard.py` and open http://127.0.0.1:8765. The standalone SQLite-backed demo requires no .env, Gemini, Sheets or Gmail account. It never sends real mail. Use `python reporting.py --offline --output reports` to generate private synthetic reports; after live Sheet setup, use `python reporting.py --live --output reports` for read-only production reporting. Keep reports private.
See V4_FEATURES.md for step-by-step demo and optional browser test commands. The new offline CI workflow includes a Playwright/Chromium smoke test; it was not executed locally because the browser binary was absent.

## V5 multi-specialist automation

See V5_AGENTS_AND_AUTOMATION.md. No Sheet schema changes are needed from V3/V4.
First use python automation.py --demo (194 simulated scheduled ticks plus 5 repeats),
then python dashboard.py and Agent monitor. With configured actual credentials,
run python doctor.py --live followed by python automation.py --live --dry-run,
and only then python automation.py --live --once. For long-running local automation
pause Actions and use python automation.py --live --watch --interval-seconds 600.
Use just one scheduler for a given live Sheet. The Actions workflow invokes the
Python supervisor via automation.py and exports an aggregate agent trace.
The unittest suite works without pytest; install requirements.txt for all live
adapters and run pytest on your own installation. No real credentials are supplied.
