"""Nivaran local demonstrator. Python 3.10+, no required packages."""

import csv, json, os, secrets, sqlite3, threading, webbrowser, time
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from engine import Engine, dot
import llm

os.chdir(Path(__file__).resolve().parent)
llm.load_dotenv(".env")
DB = os.getenv("NIVARAN_DB", "local.sqlite")
PIN = os.getenv("OFFICER_PIN", "4826")
IST = timezone(timedelta(hours=5, minutes=30))


def now():
    return datetime.now(IST)


def check(ok, msg="Invalid request"):
    if not ok:
        raise ValueError(msg)


def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def dataset(db, name, key):
    with open("data/" + name + ".csv", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    db.execute(f"DROP TABLE IF EXISTS {name}")
    db.execute(f"CREATE TABLE {name} ({key} TEXT PRIMARY KEY, payload TEXT)")
    db.executemany(
        f"INSERT INTO {name} VALUES (?,?)", [(r[key], json.dumps(r)) for r in rows]
    )
    return {
        r[key]: json.loads(r["payload"]) for r in db.execute(f"SELECT * FROM {name}")
    }


with connect() as db:
    cats = dataset(db, "grievance_category_master", "category_id")
    deps = dataset(db, "department_directory", "department_id")
    history = dataset(db, "mock_grievance_history", "grievance_id")
    for c in cats.values():
        check(c["responsible_department_id"] in deps and int(c["sla_days"]) > 0)
        check(
            all(
                c[f] in ("True", "False")
                for f in ("sensitive", "identity_hiding", "auto_resolution_allowed")
            )
        )
    for h in history.values():
        check(h["category_id"] in cats and h["department_id"] in deps)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS tickets(id TEXT PRIMARY KEY, secret TEXT, data TEXT);
    CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, ref TEXT, timestamp TEXT, actor TEXT,
      model TEXT, confidence INTEGER, tool TEXT, reasoning TEXT, policy_rule TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS outbox(ref TEXT, timestamp TEXT, channel TEXT, message TEXT);
    CREATE TABLE IF NOT EXISTS work_orders(wo_id TEXT PRIMARY KEY, grievance_id TEXT, department_id TEXT,
      assignee TEXT, status TEXT, created TEXT, notes TEXT, mock_webhook_id TEXT);
    """)
    cols = {r[1] for r in db.execute("PRAGMA table_info(events)").fetchall()}
    if "policy_rule" not in cols:
        db.execute("ALTER TABLE events ADD COLUMN policy_rule TEXT DEFAULT ''")
db.close()
model = Engine(cats, list(history.values()))
towns = deps[next(iter(deps))]["jurisdiction_mapping"].split(": ")[1].split("; ")
aliases = dict(
    zip(
        towns,
        "नांदेड अर्धापूर मुदखेड भोकर बिलोली देगलूर कंधार लोहा नायगाव हदगाव किनवट माहूर धर्माबाद उमरी हिमायतनगर मुखेड".split(),
    )
)
AI = "AI_SYSTEM"
OFF = "HUMAN_OFFICER"


def log(db, x, tool, why, actor=AI, policy_rule=""):
    rule = policy_rule or x.get("reason", "")
    model_used = (
        x.get("llm_model") or "Concept-30 / rules v1" if actor == AI else "Human"
    )
    db.execute(
        "INSERT INTO events(ref,timestamp,actor,model,confidence,tool,reasoning,policy_rule) VALUES(?,?,?,?,?,?,?,?)",
        (
            x["id"],
            now().isoformat(timespec="seconds"),
            actor,
            model_used,
            x["confidence"] if actor == AI else None,
            tool,
            why,
            rule if actor == AI else "HUMAN_ACTION",
        ),
    )


def create_work_order(db, x, note="", actor=AI):
    wo_id = "WO-" + secrets.token_hex(4).upper()
    stamp = now().isoformat(timespec="seconds")
    webhook = deps[x["dept"]]["mock_webhook_id"]
    status = "Pending review" if x.get("manual") else "Dispatched (mock)"
    db.execute(
        "INSERT INTO work_orders(wo_id,grievance_id,department_id,assignee,status,created,notes,mock_webhook_id) VALUES(?,?,?,?,?,?,?,?)",
        (wo_id, x["id"], x["dept"], x["assignee"], status, stamp, note or x["reason"], webhook),
    )
    x["work_order_id"] = wo_id
    log(
        db,
        x,
        "WorkOrder · create",
        f"{wo_id} • {x['dept']} • {webhook} • {status}",
        actor,
        "ROUTING_MASTER_LOOKUP",
    )
    return dict(
        wo_id=wo_id,
        grievance_id=x["id"],
        department_id=x["dept"],
        assignee=x["assignee"],
        status=status,
        created=stamp,
        notes=note or x["reason"],
        mock_webhook_id=webhook,
    )


def save(db, x):
    db.execute("UPDATE tickets SET data=? WHERE id=?", (json.dumps(x), x["id"]))


def allcases(db):
    return [
        json.loads(r[0])
        for r in db.execute("SELECT data FROM tickets ORDER BY rowid DESC")
    ]


def dispatch(db, x, msg, actor=AI, hook=True):
    stamp = now().isoformat(timespec="seconds")
    x["updates"].append(dict(time=stamp, message=msg, actor=actor))
    if hook:
        channel = deps[x["dept"]]["mock_webhook_id"]
        db.execute("INSERT INTO outbox VALUES(?,?,?,?)", (x["id"], stamp, channel, msg))
        log(db, x, "Dispatch · mock webhook", channel + " • " + x["status"])
    db.execute(
        "INSERT INTO outbox VALUES(?,?,?,?)", (x["id"], stamp, "Mock WhatsApp", msg)
    )
    log(db, x, "Notify · mock WhatsApp", "Tracking inbox updated")
    save(db, x)


def monitor(db, x):
    if x["status"] in ("Closed", "Resolved"):
        return
    remaining = (datetime.fromisoformat(x["due"]) - now()).total_seconds() / 3600
    alert = (
        "Overdue"
        if remaining <= 0
        else (
            "Due soon"
            if remaining <= x["sla"] * 6
            else (
                "Repeat reports"
                if len(x["matches"]) >= 2
                else "High delay risk" if x["risk"] >= 45 else ""
            )
        )
    )
    if alert and x["alert"] != alert:
        x["alert"] = alert
        log(
            db,
            x,
            "Supervisor · escalate",
            alert + " • " + str(x["risk"]) + "% historically late",
        )
        dispatch(db, x, "Supervisor alerted • " + alert)


def watch():
    while True:
        time.sleep(30)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for x in allcases(db):
                monitor(db, x)


def analyse(db, p, ref):
    text = p.get("text", "").strip()
    check(4 <= len(text) <= 1500, "Describe the issue in 4–1500 characters.")
    k = p.get("category", "")
    check(not k or k in cats)
    x = model.assess(text, k)
    llm_note = None
    if not k and not x["protected"] and x["confidence"] < 80 and llm.configured():
        llm_note = llm.classify(text, cats, towns)
        if llm_note:
            suggested = llm_note["category_id"]
            if cats[suggested]["sensitive"] == "True" or cats[suggested]["identity_hiding"] == "True":
                x = model.assess(text, suggested)
                x.update(protected=True, manual=True, reason="Protected category")
            elif llm_note["confidence"] > x["confidence"]:
                x = model.assess(text, suggested)
                x["confidence"] = max(x["confidence"], min(llm_note["confidence"], 89))
            x["llm_model"] = llm_note["model"]
            x["llm_summary"] = llm_note["summary"]
            if llm_note["urgent"]:
                x["urgent"] = True
            if llm_note["many"]:
                x["many"] = True
            x["id"] = ref
            log(
                db,
                x,
                "Intake · LLM assist",
                f"{llm_note['model']} suggested {suggested} ({llm_note['confidence']}%) • advisory only",
                AI,
                "LLM_ADVISORY_FALLBACK",
            )
    c = cats[x["category"]]
    town = p.get("town") or next(
        (t for t in towns if t.lower() in text.lower() or aliases.get(t, t) in text), ""
    ) or (llm_note["town"] if llm_note else "")
    check(not town or town in towns)
    x.update(
        id=ref,
        town=town,
        dept=c["responsible_department_id"],
        sla=int(c["sla_days"]),
        assignee=c["default_assignee"],
    )
    log(
        db,
        x,
        "Intake · classify",
        x["category"]
        + " • "
        + x["priority"]
        + " • "
        + ("taluka provided" if town else "missing taluka"),
    )
    log(
        db,
        x,
        "Memory · cosine top 3",
        ", ".join(e["id"] for e in x["evidence"]) or "No close precedent",
    )
    log(
        db,
        x,
        "Policy · master lookup",
        f"{x['reason']} • {x['category']} sensitive={c['sensitive']} hidden={c['identity_hiding']} auto={c['auto_resolution_allowed']} • threshold 80%",
    )
    return x


def submit(db, p):
    check(p.get("confirmed") is True, "Review and confirm first.")
    x = analyse(db, p, "NV-" + secrets.token_hex(4).upper())
    check(x["town"] and p.get("category"), "Select a taluka and category.")
    created = now()
    matches = []
    for y in allcases(db):
        if (
            y["category"] == x["category"]
            and y["town"] == x["town"]
            and y["status"] != "Closed"
            and created - datetime.fromisoformat(y["created"]) <= timedelta(days=7)
            and dot(x["vector"], y["vector"]) >= 0.78
        ):
            matches.append(y["id"])
    if matches and not x["manual"]:
        x.update(manual=True, reason="Possible duplicate • officer review")
    llm_summary = str(p.get("llm_summary", "")).strip()[:240]
    llm_model = str(p.get("llm_model", "")).strip()[:64]
    if llm_summary and not x.get("llm_summary"):
        x["llm_summary"] = llm_summary
    if llm_model and not x.get("llm_model"):
        x["llm_model"] = llm_model
    x.update(
        created=created.isoformat(),
        due=(created + timedelta(days=x["sla"])).isoformat(),
        matches=matches,
        group="",
        alert="",
        updates=[],
        resolution="",
        status="Human review" if x["manual"] or matches else "Assigned",
        description=(
            "Withheld • confidential review" if x["protected"] else p["text"].strip()
        ),
    )
    secret = secrets.token_hex(6).upper()
    db.execute("INSERT INTO tickets VALUES(?,?,?)", (x["id"], secret, json.dumps(x)))
    log(db, x, "Submit", "Draft confirmed", "CITIZEN")
    log(
        db,
        x,
        "Incident · compare",
        f"{len(matches)} candidates • same taluka and category, ≤7 days, cosine ≥0.78",
    )
    log(
        db,
        x,
        "Forecast · SLA",
        f"{x['late']}/{x['sample']} completed cases exceeded {x['sla']} days",
    )
    log(db, x, "Route · work order", x["dept"] + " • " + x["status"])
    create_work_order(db, x, f"Auto-routed via category master {x['category']}")
    dispatch(db, x, x["status"] + " • " + deps[x["dept"]]["department_name"])
    # Only resolve a service request fulfilled by the mock backend itself.
    if (
        x["status"] == "Assigned"
        and x["category"] == "C013"
        and any(
            term in p["text"].lower()
            for term in (
                "register a record check",
                "तपासणीची नोंद",
                "जांच का अनुरोध दर्ज",
            )
        )
    ):
        x["status"] = "Resolved"
        x["resolution"] = (
            "Mock record-check request registered as RC-"
            + x["id"]
            + ". Certificate issuance remains with Revenue. Confirm only if registration addresses your request."
        )
        log(
            db,
            x,
            "Resolution · record check",
            "Registered mock review request • awaiting citizen",
        )
        dispatch(db, x, x["resolution"])
    monitor(db, x)
    return dict(id=x["id"], secret=secret)


def change(db, x, p, officer):
    a = p.get("action")
    s = x["status"]
    if a in ("Confirm", "Dispute"):
        check(s == "Resolved", "Resolution is no longer pending.")
        x["status"] = "Closed" if a == "Confirm" else "Reopened"
        if a == "Dispute":
            x["manual"] = True
        actor = "CITIZEN"
    else:
        check(officer, "Officer access required.")
        actor = OFF
        check(s not in ("Resolved", "Closed"), "Case is awaiting feedback or closed.")
        if a == "Start":
            x["status"] = "In progress"
        elif a == "Escalate":
            x["alert"] = "Officer escalation"
        elif a == "Resolve":
            note = p.get("note", "").strip()
            check(5 <= len(note) <= 400, "Enter a resolution note.")
            x.update(resolution=note, status="Resolved")
        elif a == "Assign":
            check(p.get("dept") in deps)
            x["dept"] = p["dept"]
            x["assignee"] = deps[x["dept"]]["department_name"] + " • Duty officer"
            x["status"] = "Assigned"
        elif a == "Group":
            check(x["matches"] and not x["group"])
            related = allcases(db)
            roots = {
                y["group"] for y in related if y["id"] in x["matches"] and y["group"]
            }
            x["group"] = min(roots) if roots else "INC-" + x["id"][3:]
            for y in related:
                if y["id"] in x["matches"] or y["group"] in roots:
                    y["group"] = x["group"]
                    log(db, y, "Group", x["group"], OFF)
                    dispatch(db, y, "Linked to " + x["group"], OFF, False)
        else:
            raise ValueError("Unknown action")
    log(db, x, a, x["status"] + " • " + x["dept"] + " " + x["group"], actor)
    dispatch(
        db,
        x,
        a
        + " • "
        + x["status"]
        + " • "
        + deps[x["dept"]]["department_name"]
        + " "
        + x["group"],
        actor,
    )
    return {"ok": True}


def compute_stats(db):
    cases = allcases(db)
    open_cases = [x for x in cases if x["status"] not in ("Resolved", "Closed")]
    by_dept = {}
    for x in cases:
        d = x["dept"]
        by_dept[d] = by_dept.get(d, 0) + 1
    wo_count = db.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0]
    ev_count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    return dict(
        total=len(cases),
        open=len(open_cases),
        human_review=sum(1 for x in cases if x["status"] == "Human review"),
        sensitive=sum(1 for x in cases if x.get("protected")),
        duplicates=sum(1 for x in cases if x.get("group") or x.get("matches")),
        alerts=sum(1 for x in open_cases if x.get("alert")),
        reopened=sum(1 for x in cases if x["status"] == "Reopened"),
        resolved=sum(1 for x in cases if x["status"] == "Resolved"),
        closed=sum(1 for x in cases if x["status"] == "Closed"),
        work_orders=wo_count,
        events=ev_count,
        by_department=by_dept,
    )


def api(db, path, p, pin):
    officer = secrets.compare_digest(pin.encode(), PIN.encode()) and bool(PIN)
    if path == "config":
        return dict(
            cats=cats,
            deps=deps,
            towns=towns,
            aliases=aliases,
            count=len(history),
            llm_enabled=llm.configured(),
            llm_model=llm.model_name() if llm.configured() else "local-only",
        )
    if path == "draft":
        x = analyse(db, p, "D-" + secrets.token_hex(4))
        missing = []
        if not x["town"]:
            missing.append("taluka")
        if x["confidence"] == 0 or (not p.get("category") and x["confidence"] < 70):
            missing.append("category")
        out = {
            k: x[k]
            for k in (
                "town",
                "category",
                "confidence",
                "manual",
                "priority",
                "reason",
                "dept",
                "sla",
                "protected",
                "sentiment",
                "urgent",
                "many",
                "risk",
                "late",
                "sample",
            )
        }
        out["evidence"] = x["evidence"]
        out["missing"] = missing
        out["llm_model"] = x.get("llm_model", "")
        out["llm_summary"] = x.get("llm_summary", "")
        out["policy_flags"] = dict(
            sensitive=cats[x["category"]]["sensitive"] == "True",
            identity_hiding=cats[x["category"]]["identity_hiding"] == "True",
            auto_resolution_allowed=cats[x["category"]]["auto_resolution_allowed"] == "True",
        )
        return out
    if path == "grievances":
        return submit(db, p)
    if path in ("queue", "audit", "outbox", "history", "work-orders", "stats"):
        check(officer, "Incorrect officer PIN.")
        if path == "queue":
            return allcases(db)
        if path == "history":
            q = (p.get("q") or "").strip()
            cat_filter = (p.get("category") or "").strip()
            limit = min(50, max(1, int(p.get("limit") or 20)))
            if q or cat_filter or p.get("limit"):
                return model.search_history(q, cat_filter, limit)
            return list(history.values())
        if path == "work-orders":
            if p.get("grievance_id"):
                r = db.execute(
                    "SELECT data FROM tickets WHERE id=?", (p["grievance_id"],)
                ).fetchone()
                check(r is not None, "Grievance not found.")
                x = json.loads(r[0])
                if p.get("department_id") and p["department_id"] in deps:
                    x["dept"] = p["department_id"]
                    x["assignee"] = deps[x["dept"]]["department_name"] + " • Duty officer"
                wo = create_work_order(db, x, (p.get("notes") or "").strip(), OFF)
                save(db, x)
                return wo
            return [
                dict(r)
                for r in db.execute(
                    "SELECT * FROM work_orders ORDER BY rowid DESC LIMIT 200"
                )
            ]
        if path == "stats":
            return compute_stats(db)
        return [
            dict(r)
            for r in db.execute(
                "SELECT * FROM "
                + ("events" if path == "audit" else "outbox")
                + " ORDER BY rowid DESC LIMIT 500"
            )
        ]
    check(path in ("track", "action"))
    r = db.execute("SELECT * FROM tickets WHERE id=?", (p.get("id"),)).fetchone()
    check(
        r
        and (
            officer
            or secrets.compare_digest(
                r["secret"].encode(), p.get("secret", "").encode()
            )
        ),
        "Check the reference and private code.",
    )
    x = json.loads(r["data"])
    if path == "action":
        return change(db, x, p, officer)
    return {
        k: x[k]
        for k in (
            "id",
            "status",
            "dept",
            "due",
            "updates",
            "resolution",
            "category",
            "town",
        )
    }


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, mime="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def is_officer(self):
        pin = self.headers.get("X-Pin", "")
        return secrets.compare_digest(pin.encode(), PIN.encode()) and bool(PIN)

    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path
        files = {
            "/": ("index.html", "text/html"),
            "/ui.js": ("ui.js", "text/javascript"),
            "/style.css": ("style.css", "text/css"),
        }
        if route in files:
            f, m = files[route]
            return self.reply(Path(f).read_bytes(), m)
        try:
            if route == "/api/categories":
                return self.reply(json.dumps(list(cats.values())).encode())
            if route == "/api/departments":
                return self.reply(json.dumps(list(deps.values())).encode())
            if route == "/api/grievances/history":
                qs = parse_qs(parsed.query)
                q = (qs.get("q", [""])[0] or "").strip()
                category = (qs.get("category", [""])[0] or "").strip()
                limit = min(50, max(1, int(qs.get("limit", ["15"])[0] or 15)))
                return self.reply(
                    json.dumps(model.search_history(q, category, limit)).encode()
                )
            if route == "/api/audit-logs":
                check(self.is_officer(), "Incorrect officer PIN.")
                with connect() as db:
                    rows = [
                        dict(r)
                        for r in db.execute(
                            "SELECT * FROM events ORDER BY rowid DESC LIMIT 500"
                        )
                    ]
                return self.reply(json.dumps(rows).encode())
            if route == "/api/work-orders":
                check(self.is_officer(), "Incorrect officer PIN.")
                with connect() as db:
                    rows = [
                        dict(r)
                        for r in db.execute(
                            "SELECT * FROM work_orders ORDER BY rowid DESC LIMIT 200"
                        )
                    ]
                return self.reply(json.dumps(rows).encode())
            if route == "/api/stats":
                check(self.is_officer(), "Incorrect officer PIN.")
                with connect() as db:
                    return self.reply(json.dumps(compute_stats(db)).encode())
            return self.send_error(404)
        except ValueError as e:
            code = 401 if "PIN" in str(e) else 400
            return self.reply(json.dumps({"error": str(e)}).encode(), code=code)

    def do_PATCH(self):
        try:
            parts = self.path.strip("/").split("/")
            check(
                len(parts) == 4
                and parts[0] == "api"
                and parts[1] == "grievances"
                and parts[3] in ("assign", "status"),
                "Invalid endpoint.",
            )
            check(self.is_officer(), "Officer access required.")
            n = int(self.headers.get("Content-Length", 0))
            check(
                0 < n <= 16000 and self.headers.get_content_type() == "application/json"
            )
            p = json.loads(self.rfile.read(n))
            gid, op = parts[2], parts[3]
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                r = db.execute("SELECT * FROM tickets WHERE id=?", (gid,)).fetchone()
                check(r is not None, "Grievance not found.")
                x = json.loads(r["data"])
                if op == "assign":
                    dept = p.get("department_id") or p.get("dept")
                    check(dept in deps, "Invalid department_id.")
                    x["dept"] = dept
                    x["assignee"] = p.get("assignee") or (
                        deps[dept]["department_name"] + " • Duty officer"
                    )
                    if x["status"] not in ("Resolved", "Closed"):
                        x["status"] = "Assigned"
                    log(db, x, "Assign · PATCH", f"{dept} • {x['assignee']}", OFF)
                    dispatch(
                        db,
                        x,
                        f"Assigned • {deps[dept]['department_name']}",
                        OFF,
                    )
                else:
                    status = p.get("status", "")
                    allowed = (
                        "Assigned",
                        "Human review",
                        "In progress",
                        "Reopened",
                        "Resolved",
                        "Closed",
                    )
                    check(status in allowed, "Invalid status.")
                    if status == "Closed" and x.get("protected"):
                        check(
                            p.get("human_confirmed") is True,
                            "Sensitive case closure requires human confirmation.",
                        )
                    x["status"] = status
                    if p.get("resolution_note"):
                        x["resolution"] = str(p["resolution_note"]).strip()[:400]
                    log(db, x, "Status · PATCH", f"status={status}", OFF)
                    dispatch(db, x, f"Status updated • {status}", OFF)
                return self.reply(json.dumps({"ok": True, "id": gid, "status": x["status"], "dept": x["dept"]}).encode())
        except (ValueError, KeyError, AttributeError, TypeError) as e:
            return self.reply(
                json.dumps(
                    {"error": str(e) if type(e) == ValueError else "Invalid data"}
                ).encode(),
                code=400,
            )

    def do_HEAD(self):
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
        else:
            self.send_error(404)

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", 0))
            check(
                0 < n <= 16000 and self.headers.get_content_type() == "application/json"
            )
            p = json.loads(self.rfile.read(n))
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                result = api(
                    db,
                    self.path.removeprefix("/api/"),
                    p,
                    self.headers.get("X-Pin", ""),
                )
            self.reply(json.dumps(result).encode())
        except (ValueError, KeyError, AttributeError, TypeError) as e:
            self.reply(
                json.dumps(
                    {"error": str(e) if type(e) == ValueError else "Invalid data"}
                ).encode(),
                code=400,
            )


def _trace_bg():
    root = (
        os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL") or ""
    ).rstrip("/")
    pk = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
    sk = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
    if not (root.startswith("https://") and pk and sk):
        return
    try:
        import trace_export
    except Exception:
        return
    while True:
        time.sleep(10)
        try:
            with connect() as db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS exported(seq INTEGER PRIMARY KEY)"
                )
                trace_export.export_once(db, root, pk, sk, limit=50)
        except Exception:
            pass


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8765"))
    host = os.getenv("HOST", "0.0.0.0" if os.getenv("PORT") else "127.0.0.1")
    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=watch, daemon=True).start()
    if os.getenv("PORT"):
        threading.Thread(target=_trace_bg, daemon=True).start()
    url = f"http://{host}:{port}"
    print(f"Nivaran {url}", flush=True)
    if not os.getenv("NO_BROWSER") and not os.getenv("PORT"):
        webbrowser.open(url)
    server.serve_forever()
