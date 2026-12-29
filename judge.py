"""Isolated, read-only trace viewer. Only serve synthetic demonstration runs."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import escape
import sqlite3, os
from pathlib import Path
from extensions import redact_pii

os.chdir(Path(__file__).resolve().parent)


class Viewer(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            return self.send_error(404)
        db = sqlite3.connect(
            Path(os.getenv("NIVARAN_DB", "local.sqlite")).resolve().as_uri()
            + "?mode=ro",
            uri=True,
        )
        cols = {r[1] for r in db.execute("PRAGMA table_info(events)").fetchall()}
        if "policy_rule" in cols:
            rows = db.execute(
                "SELECT ref,timestamp,actor,tool,model,confidence,reasoning,policy_rule FROM events ORDER BY seq DESC LIMIT 250"
            ).fetchall()
        else:
            rows = [
                (*r, "")
                for r in db.execute(
                    "SELECT ref,timestamp,actor,tool,model,confidence,reasoning FROM events ORDER BY seq DESC LIMIT 250"
                ).fetchall()
            ]
        db.close()
        ai_n = sum(1 for r in rows if r[2] == "AI_SYSTEM")
        hum_n = sum(1 for r in rows if r[2] == "HUMAN_OFFICER")
        html = f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
        <meta http-equiv=refresh content=10><title>Nivaran | Trace viewer</title>
        <style>body{{font:16px/1.6 system-ui;background:#eff6f3;color:#123639;margin:4% auto;width:min(92%,1024px)}}article{{background:white;padding:20px;margin:10px 0;border-radius:14px}}small{{color:#486961}}b{{color:#007665}}.chip{{display:inline-block;background:#dff2ec;color:#065f50;border-radius:20px;padding:3px 10px;font-size:12px;font-weight:600;margin-left:6px}}.warn{{background:#fff0d6;color:#874b05}}</style>
        <h1>Nivaran / Agent traces</h1>HackFusion 4.0 • Synthetic runs only • Latest 250 events • Refreshes every 10 seconds
        <p><span class="chip">{len(rows)} events</span><span class="chip">{ai_n} AI_SYSTEM</span><span class="chip">{hum_n} HUMAN_OFFICER</span></p>"""
        for ref, stamp, actor, tool, model, confidence, reason, policy_rule in rows:
            rule_badge = ""
            if policy_rule:
                cls = "chip warn" if ("Protected" in policy_rule or "Uncertain" in policy_rule) else "chip"
                rule_badge = f'<span class="{cls}">{escape(policy_rule)}</span>'
            html += f'<article><small>{escape(ref)} · {escape(stamp)} · {escape(actor)} · {escape(model)} {str(confidence)+"%" if confidence is not None else ""}</small>{rule_badge}<br><b>{escape(tool)}</b><br>{escape(redact_pii(reason))}</article>'
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(html.encode())


if __name__ == "__main__":
    print("Read-only demo traces at http://127.0.0.1:8766")
    ThreadingHTTPServer(("127.0.0.1", 8766), Viewer).serve_forever()
