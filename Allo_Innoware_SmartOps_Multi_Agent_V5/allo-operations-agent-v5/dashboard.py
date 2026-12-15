"""Loopback-only offline operations dashboard; no third-party web dependencies."""
import argparse
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from simulator import SandboxStore, Conflict

ASSETS = Path(__file__).with_name("dashboard")
MAX_BODY = 8192

def handler_for(store, token, host):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            # Do not print request payloads or URLs.
            pass
        def respond(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)
        def json(self, status, data):
            self.respond(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        def valid_host(self):
            return self.headers.get("Host") == host
        def do_GET(self):
            if not self.valid_host():
                self.json(403, {"error":"Unexpected host."}); return
            try:
                if self.path == "/api/state":
                    self.json(200, {**store.read(), "token": token})
                elif self.path in ("/", "/app.js", "/style.css"):
                    path, mime = {"/": ("index.html","text/html"), "/app.js": ("app.js","text/javascript"),
                                  "/style.css": ("style.css","text/css")}[self.path]
                    self.respond(200, (ASSETS/path).read_bytes(), mime+"; charset=utf-8")
                else:
                    self.json(404, {"error":"Not found."})
            except Exception:
                self.json(500, {"error":"Could not open sandbox state."})
        def do_POST(self):
            if self.path != "/api/action":
                self.json(404, {"error":"Not found."}); return
            origin = self.headers.get("Origin")
            if not self.valid_host() or (origin is not None and origin != "http://"+host) or not hmac.compare_digest(self.headers.get("X-Sandbox-Token", "").encode("utf-8"), token.encode("utf-8")):
                self.json(403, {"error":"Invalid sandbox request."}); return
            if self.headers.get("Content-Type","").split(";")[0] != "application/json":
                self.json(415, {"error":"JSON required."}); return
            try:
                length = int(self.headers.get("Content-Length","0"))
                if not 0 < length <= MAX_BODY:
                    self.json(413, {"error":"Invalid request size."}); return
                command = json.loads(self.rfile.read(length))
                if not isinstance(command, dict):
                    raise ValueError("Expected a JSON object.")
                self.json(200, {**store.mutate(command.pop("revision", None), command), "token": token})
            except Conflict as e:
                self.json(409, {"error":str(e)})
            except (ValueError, TypeError, KeyError) as e:
                self.json(400, {"error":str(e)})
            except Exception:
                self.json(500, {"error":"Sandbox operation failed; transaction was not committed if processing failed."})
    return Handler

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--database", type=Path, default=Path(".sandbox")/"training.sqlite3")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Use a port from 1024 to 65535.")
    host = f"127.0.0.1:{args.port}"
    store = SandboxStore(args.database)
    with ThreadingHTTPServer(("127.0.0.1",args.port),handler_for(store,secrets.token_urlsafe(32),host)) as server:
        print(f"Allo Operations Sandbox: http://{host}\nCredentials-free. No real email, Sheets or Gemini requests. Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
if __name__ == "__main__":
    main()
