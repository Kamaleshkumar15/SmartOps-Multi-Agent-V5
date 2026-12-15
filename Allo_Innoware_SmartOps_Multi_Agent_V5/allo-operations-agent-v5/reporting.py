"""Export deterministic operational intelligence, offline or from a read-only Sheet connection."""
import argparse
import csv
import html
import json
from pathlib import Path
from config import Settings
from insights import build_report
from sheets import GoogleSheet, connect

def spreadsheet_safe(value):
    """Prevent spreadsheet formula execution when a CSV is opened by a human."""
    if value is None:
        return ""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value

def csv_file(path, rows, headers):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows({k: spreadsheet_safe(row.get(k)) for k in headers} for row in rows)

def flatten(row):
    next_alert = row["next_alert"]
    return {**row, "next_alert": next_alert["kind"], "next_alert_at": next_alert["at"],
            "next_alert_state": next_alert["state"]}

def report_html(report):
    escape = lambda v: html.escape(str(v if v is not None else "—"), quote=True)
    def table(rows, columns):
        return ("<table><thead><tr>" + "".join("<th>"+escape(n)+"</th>" for n in columns) +
                "</tr></thead><tbody>" + ("".join("<tr>"+"".join("<td>"+escape(r.get(k))+"</td>" for k in columns)+"</tr>" for r in rows) or
                '<tr><td colspan="'+str(len(columns))+'">No rows</td></tr>') + "</tbody></table>")
    cards = "".join('<div class="metric"><small>'+escape(k.replace("_", " ").title())+'</small><b>'+escape(v)+'</b></div>' for k,v in report["summary"].items())
    return """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Allo Operations | SLA Report</title>
<style>body{font:15px system-ui;color:#14283d;background:#f3f7f9;margin:0}main{max-width:1400px;margin:auto;padding:32px}h1{font-size:29px;margin:8px 0}h2{margin-top:32px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:12px}.metric{background:white;border:1px solid #dfe6ec;border-radius:10px;padding:15px}.metric small{display:block;color:#51657a}.metric b{font-size:27px;display:block;margin-top:8px}table{border-collapse:collapse;background:white;width:100%;font-size:13px}td,th{padding:12px;border-bottom:1px solid #e2e8ee;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#14364c;color:white}.scroll{overflow:auto}p{color:#526578}</style></head><body><main>
<h1>Allo Innoware — Operational intelligence</h1><p>Read-only report. As of """+escape(report["as_of"])+""" · Test mode: """+escape(report["test_mode"])+""" · Forecasts are eligibility estimates, not delivery guarantees.</p><div class="grid">"""+cards+"""</div><h2>Priority work queue</h2><div class="scroll">"""+table([flatten(r) for r in report["open_cycles"]], ["employee","task","status","due_at","risk","hours_overdue","next_alert","next_alert_at","next_alert_state"])+"""</div><h2>Employee performance (all recorded cycles)</h2><div class="scroll">"""+table(report["employees"],["employee","open","overdue","escalated","completed","on_time_pct","unacknowledged","invalid_proof"])+"""</div><h2>Audit reconciliation</h2><div class="scroll">"""+table(report["findings"],["severity","code","cycle_id","description"])+"""</div><p>Private operational information. Share only with authorized staff. No proof, recipient addresses or email bodies are exported.</p></main></body></html>"""
def export(report, directory):
    directory = Path(directory); directory.mkdir(parents=True, exist_ok=True)
    (directory/"report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
    (directory/"report.html").write_text(report_html(report), encoding="utf-8")
    csv_file(directory/"priority_queue.csv", [flatten(r) for r in report["open_cycles"]],
             ["cycle_id","employee","task","status","stored_status","due_at","hours_overdue","risk","proof_required","proof_invalid","acknowledged","next_alert","next_alert_at","next_alert_state"])
    csv_file(directory/"employee_performance.csv", report["employees"],
             ["employee","open","pending","overdue","escalated","scheduled","completed","on_time","on_time_pct","unacknowledged","invalid_proof","critical"])
    csv_file(directory/"audit_findings.csv", report["findings"], ["severity","code","cycle_id","description"])
    return directory

def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--live", action="store_true")
    p.add_argument("--output", type=Path, default=Path("reports"))
    args = p.parse_args()
    if args.live:
        book, _ = connect()
        snapshot = GoogleSheet(book).load()
        cfg = Settings.from_rows(snapshot.rows("Config"))
        now = cfg.now()
    else:
        from scenarios import fixture, at, tick, row
        import os
        os.environ["TEST_EMAIL_RECIPIENT"] = "sandbox@example.com"
        repo, mailer = fixture()
        tick(repo, mailer, at())
        row(repo, "PORTAL-A")["Ticket_ID_or_Link"] = "OPS-701"
        tick(repo, mailer, at(10))
        tick(repo, mailer, at(17))
        now = at(17, 10)
        snapshot = repo.load()
        cfg = Settings.from_rows(snapshot.rows("Config"))
    report = build_report(snapshot, cfg, now)
    export(report, args.output)
    print(f"Report files saved in {args.output}. Read-only; no real email sent.")
    return int(any(r["severity"] == "ERROR" for r in report["findings"]))

if __name__ == "__main__":
    raise SystemExit(main())
