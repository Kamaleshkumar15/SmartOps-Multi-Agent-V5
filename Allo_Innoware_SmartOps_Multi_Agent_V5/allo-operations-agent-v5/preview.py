"""Safe local HTML preview of deterministic new-digest plans (no external AI/mail)."""
from dataclasses import replace
from html import escape
from pathlib import Path
from alerts import plan,context,ContextSheet
from ai_writer import write_email

def build(snap,repo,tasks,cfg,now):
    view=ContextSheet(snap,repo);offline=replace(cfg,ai_enabled=False)
    return [{"kind":kind,"logical_recipient":recipient,"cycle_ids":[r["Cycle_ID"] for r in rows],**write_email(kind,context(rows,view,cfg,now),offline)}
            for kind,recipient,_,_,rows in plan(snap,tasks,cfg,now)]

def write_html(path,previews):
    sections=[]
    for p in previews:
        # Render escaped text to prevent an arbitrary task label from injecting HTML.
        sections.append("<section><h2>"+escape(p["subject"])+"</h2><p><b>Logical recipient:</b> "+escape(p["logical_recipient"])+"</p><pre>"+escape(p["body_text"])+"</pre></section>")
    document="<!doctype html><html lang='en'><meta charset='utf-8'><title>Allo delivery preview</title><style>body{font:16px system-ui;background:#f2f6f8;color:#15324b;max-width:940px;margin:30px auto;padding:20px}section{background:white;border:1px solid #d0dce3;border-radius:10px;padding:20px;margin:16px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 system-ui}h1,h2{margin-top:0}</style><h1>Allo email preview</h1><p>Read-only simulation. No email sent. No Gemini call. Logical recipients shown; test routing is not applied here.</p>"+("".join(sections) or "<p>No new eligible digests.</p>")+"</html>"
    Path(path).write_text(document,encoding="utf-8")
