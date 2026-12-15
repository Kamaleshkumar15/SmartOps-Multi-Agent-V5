"""Optional end-to-end browser test. Requires playwright and its Chromium runtime."""
import argparse
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from http.server import ThreadingHTTPServer
from dashboard import handler_for
from simulator import SandboxStore

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,default=Path("evidence")/"ui")
    p.add_argument("--chromium-path")
    args=p.parse_args()
    from playwright.sync_api import sync_playwright, expect
    args.output.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp:
        store=SandboxStore(Path(tmp)/"ui.sqlite3")
        server=ThreadingHTTPServer(("127.0.0.1",0),handler_for(store,"initial","127.0.0.1"))
        host=f"127.0.0.1:{server.server_port}"
        server.RequestHandlerClass=handler_for(store,secrets.token_urlsafe(32),host)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=args.chromium_path,headless=True)
                page=browser.new_page(viewport={"width":1440,"height":960})
                errors=[]
                page.on("pageerror",lambda exc:errors.append(str(exc)))
                page.on("console",lambda msg: errors.append(msg.text) if msg.type=="error" else None)
                page.goto("http://"+host)
                expect(page.locator("#clock")).to_have_text("2026-12-14 08:50")
                page.screenshot(path=args.output/"overview.png",full_page=True)
                page.get_by_role("button",name="+10 min",exact=True).click()
                expect(page.locator("#clock")).to_have_text("2026-12-14 09:00")
                page.get_by_role("button",name="Task tracker",exact=True).click()
                card=page.locator(".task-card").filter(has_text="Portal Task A")
                card.locator("input").fill("OPS-123")
                card.get_by_role("button",name="Save proof & run").click()
                expect(page.get_by_role("status")).to_contain_text("1 completed")
                page.screenshot(path=args.output/"tracker.png",full_page=True)
                page.locator("#time-input").fill("2026-12-14T17:00")
                page.get_by_role("button",name="Advance & run").click()
                expect(page.locator("#clock")).to_have_text("2026-12-14 17:00")
                page.get_by_role("button",name="Email outbox",exact=True).click()
                expect(page.locator("#outbox details")).to_have_count(5)
                page.screenshot(path=args.output/"outbox.png",full_page=True)
                page.get_by_role("button",name="Agent monitor",exact=True).click()
                expect(page.locator("#agent-specs tbody tr")).to_have_count(10)
                expect(page.locator("#agent-trace")).to_contain_text("Sla Planner")
                page.screenshot(path=args.output/"agent-monitor.png",full_page=True)
                page.get_by_role("button",name="Audit & runs",exact=True).click()
                expect(page.locator("#findings")).to_contain_text("No records")
                page.get_by_role("button",name="Overview",exact=True).click()
                page.set_viewport_size({"width":390,"height":844})
                page.screenshot(path=args.output/"mobile.png",full_page=True)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"),"Mobile layout overflows"
                assert not errors,errors
                browser.close()
                print("PASS: Browser clock, proof, manager email, audit and mobile smoke tests")
        finally:
            server.shutdown();server.server_close();thread.join(2)
if __name__=="__main__":
    main()
