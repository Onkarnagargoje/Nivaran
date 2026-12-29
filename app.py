"""Nivaran local demonstrator. Python 3.10+, no required packages."""

import csv, io, json, os, secrets, sqlite3, threading, webbrowser, time
from datetime import datetime, timezone, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from engine import Engine, dot
import llm
import extensions as ext
import auth

os.chdir(Path(__file__).resolve().parent)
llm.load_dotenv(".env")
DB = os.getenv("NIVARAN_DB", "local.sqlite")
PIN = os.getenv("OFFICER_PIN", "4826")
IST = timezone(timedelta(hours=5, minutes=30))
_CLOCK_OFFSET_HOURS = 0.0
SCHEMA_ADDITIONS = {}
POLICY_VERSION = "V1"
LIMITER = auth.RateLimiter(max_requests=int(os.getenv("RATE_LIMIT_PER_MIN", "180")), window_seconds=60)


def now():
    return datetime.now(IST) + timedelta(hours=_CLOCK_OFFSET_HOURS)


def check(ok, msg="Invalid request"):
    if not ok:
        raise ValueError(msg)


def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=10000")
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
    CREATE TABLE IF NOT EXISTS policy_versions(version TEXT PRIMARY KEY, applied_at TEXT, payload TEXT, summary TEXT);
    CREATE TABLE IF NOT EXISTS tasks(task_id TEXT PRIMARY KEY, grievance_id TEXT, title TEXT,
      owner_dept TEXT, depends_on TEXT DEFAULT '', deadline TEXT, status TEXT,
      transfer_count INTEGER DEFAULT 0, transfer_history TEXT DEFAULT '[]', loop_blocked INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS evidence(ev_id TEXT PRIMARY KEY, grievance_id TEXT, created TEXT,
      before_hash TEXT, after_hash TEXT, result_json TEXT);
    CREATE TABLE IF NOT EXISTS idempotency_keys(client_key TEXT PRIMARY KEY, grievance_id TEXT, secret TEXT, created TEXT);
    CREATE TABLE IF NOT EXISTS sim_state(key TEXT PRIMARY KEY, val TEXT);
    """)
    auth.init_users_table(db)
    cols = {r[1] for r in db.execute("PRAGMA table_info(events)").fetchall()}
    if "policy_rule" not in cols:
        db.execute("ALTER TABLE events ADD COLUMN policy_rule TEXT DEFAULT ''")
    # Restore simulated clock offset & live applied policy versions across restarts
    row_clk = db.execute("SELECT val FROM sim_state WHERE key='offset_hours'").fetchone()
    if row_clk:
        _CLOCK_OFFSET_HOURS = float(row_clk[0])
    for pv in db.execute("SELECT version, payload FROM policy_versions ORDER BY rowid ASC"):
        pdata = json.loads(pv["payload"])
        POLICY_VERSION = pv["version"]
        for cid, patch in (pdata.get("category_changes") or {}).items():
            if cid in cats:
                for fk, fv in patch.items():
                    cats[cid][fk] = str(fv) if fk in ("sensitive", "identity_hiding", "auto_resolution_allowed", "sla_days") else fv
        for cid, fields in (pdata.get("schema_additions") or {}).items():
            cur = SCHEMA_ADDITIONS.setdefault(cid, [])
            existing = {f["name"] for f in cur}
            for f in fields:
                if f["name"] not in existing:
                    cur.append(f)
                    existing.add(f["name"])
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
    safe_why = ext.redact_pii(why)
    db.execute(
        "INSERT INTO events(ref,timestamp,actor,model,confidence,tool,reasoning,policy_rule) VALUES(?,?,?,?,?,?,?,?)",
        (
            x["id"],
            now().isoformat(timespec="seconds"),
            actor,
            model_used,
            x["confidence"] if actor == AI else None,
            tool,
            safe_why,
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


def escalate_case(db, x, trigger_key, reason_text, actor=AI):
    """Idempotent one-level escalation (Duty Officer -> Supervisor -> Senior Officer -> Human Intervention)."""
    processed = x.setdefault("processed_triggers", [])
    if trigger_key in processed:
        return False
    processed.append(trigger_key)
    cur_lvl = int(x.get("esc_level", 0))
    nxt_lvl = min(len(ext.ESC_LEVELS) - 1, cur_lvl + 1)
    owner_name, next_hours = ext.ESC_LEVELS[nxt_lvl]
    prev_due = x.get("due", "")
    hist = x.setdefault("esc_history", [])
    stamp = now().isoformat(timespec="seconds")
    hist.append(
        dict(
            time=stamp,
            from_level=ext.ESC_LEVELS[cur_lvl][0],
            to_level=owner_name,
            trigger=trigger_key,
            reason=reason_text,
            previous_due=prev_due,
        )
    )
    x["esc_level"] = nxt_lvl
    x["esc_owner"] = owner_name
    x["alert"] = (
        "Human intervention required" if nxt_lvl >= 3 else f"Escalated · {owner_name}"
    )
    if next_hours > 0:
        x["due"] = (now() + timedelta(hours=next_hours)).isoformat()
    if nxt_lvl >= 3:
        x["manual"] = True
    log(
        db,
        x,
        "Escalation · ladder",
        f"{ext.ESC_LEVELS[cur_lvl][0]} → {owner_name} • {reason_text} (trigger={trigger_key})",
        actor,
        "ESCALATION_LADDER_V1",
    )
    dispatch(
        db,
        x,
        f"Escalated to {owner_name} • {reason_text}",
        actor,
    )
    return True


def monitor(db, x):
    if x["status"] in ("Closed", "Resolved"):
        return
    remaining = (datetime.fromisoformat(x["due"]) - now()).total_seconds() / 3600
    if remaining <= 0:
        lvl = int(x.get("esc_level", 0))
        if lvl < len(ext.ESC_LEVELS) - 1:
            escalate_case(
                db,
                x,
                f"sla_miss_L{lvl}_{x.get('due', '')[:16]}",
                f"Missed deadline ({ext.ESC_LEVELS[lvl][0]})",
            )
        elif x.get("alert") != "Human intervention required":
            x["alert"] = "Human intervention required"
            x["manual"] = True
            log(
                db,
                x,
                "Supervisor · escalate",
                "Senior Officer deadline missed • flagged for human intervention",
                AI,
                "HUMAN_INTERVENTION_REQUIRED",
            )
            dispatch(db, x, "Human intervention required • Senior deadline missed")
        return
    alert = (
        "Due soon"
        if remaining <= x["sla"] * 6
        else (
            "Repeat reports"
            if len(x["matches"]) >= 2
            else "High delay risk" if x["risk"] >= 45 else ""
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
    injection_hits = ext.scan_injection(text)
    x = model.assess(text, k)
    x["injection_flags"] = injection_hits
    x["id"] = ref
    if injection_hits:
        x["manual"] = True
        log(
            db,
            x,
            "Security · injection blocked",
            "; ".join(h["label"] for h in injection_hits) + " • treated as untrusted text; permissions unchanged",
            AI,
            "PROMPT_INJECTION_BLOCKED",
        )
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
    # Ext 05: Idempotent submission so offline retries never create duplicate tickets
    client_key = str(p.get("client_request_id", "")).strip()[:80]
    if client_key:
        prev = db.execute(
            "SELECT grievance_id, secret FROM idempotency_keys WHERE client_key=?",
            (client_key,),
        ).fetchone()
        if prev:
            return dict(
                id=prev["grievance_id"],
                secret=prev["secret"],
                deduplicated_retry=True,
            )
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
    extra_fields = p.get("extra_fields") or {}
    if not isinstance(extra_fields, dict):
        extra_fields = {}
    extra_fields = {
        str(k)[:40]: str(v).strip()[:200]
        for k, v in extra_fields.items()
        if str(v).strip()
    }
    schema_missing = [
        f["name"]
        for f in SCHEMA_ADDITIONS.get(x["category"], [])
        if f.get("required") and not extra_fields.get(f["name"])
    ]
    x.update(
        created=created.isoformat(),
        due=(created + timedelta(days=x["sla"])).isoformat(),
        matches=matches,
        group="",
        alert="",
        updates=[],
        resolution="",
        policy_version=POLICY_VERSION,
        extra_fields=extra_fields,
        missing_fields=schema_missing,
        esc_level=0,
        esc_owner=ext.ESC_LEVELS[0][0],
        esc_history=[],
        processed_triggers=[],
        reminders_sent=0,
        status="Human review" if x["manual"] or matches else "Assigned",
        description=(
            "Withheld • confidential review"
            if x["protected"]
            else ext.redact_pii(p["text"].strip())
        ),
    )
    secret = secrets.token_hex(6).upper()
    db.execute("INSERT INTO tickets VALUES(?,?,?)", (x["id"], secret, json.dumps(x)))
    if client_key:
        db.execute(
            "INSERT INTO idempotency_keys(client_key,grievance_id,secret,created) VALUES(?,?,?,?)",
            (client_key, x["id"], secret, created.isoformat(timespec="seconds")),
        )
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
            escalate_case(
                db,
                x,
                f"dispute_{len(x.get('updates', []))}",
                "Citizen disputed proposed resolution",
                "CITIZEN",
            )
        actor = "CITIZEN"
    else:
        check(officer, "Officer access required.")
        actor = OFF
        check(s not in ("Resolved", "Closed"), "Case is awaiting feedback or closed.")
        if a == "Start":
            x["status"] = "In progress"
        elif a == "Escalate":
            escalate_case(
                db,
                x,
                f"manual_esc_{len(x.get('esc_history', []))}",
                "Officer requested escalation",
                OFF,
            )
        elif a == "Resolve":
            # Ext 03: Grievance must stay open until all linked required tasks are complete
            pending_tasks = db.execute(
                "SELECT task_id, title FROM tasks WHERE grievance_id=? AND status!='Completed'",
                (x["id"],),
            ).fetchall()
            check(
                not pending_tasks,
                "Complete all linked department tasks first: "
                + ", ".join(r["task_id"] for r in pending_tasks),
            )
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


def apply_policy_update(db, payload):
    """Ext 01: Atomically validate and apply live policy/schema update (idempotent by version)."""
    global POLICY_VERSION
    version = ext.validate_policy_update(payload, cats, deps)
    existing = db.execute(
        "SELECT version, applied_at, summary FROM policy_versions WHERE version=?",
        (version,),
    ).fetchone()
    if existing:
        return dict(
            ok=True,
            version=version,
            idempotent_skip=True,
            message=f"Policy {version} was already applied — no duplicate work order created.",
            applied_at=existing["applied_at"],
            summary=existing["summary"],
        )
    changes = payload.get("category_changes") or {}
    schema_add = payload.get("schema_additions") or {}
    for cid, patch in changes.items():
        for fk, fv in patch.items():
            cats[cid][fk] = (
                str(fv)
                if fk in ("sensitive", "identity_hiding", "auto_resolution_allowed", "sla_days")
                else fv
            )
    for cid, fields in schema_add.items():
        cur = SCHEMA_ADDITIONS.setdefault(cid, [])
        seen = {f["name"] for f in cur}
        for f in fields:
            if f["name"] not in seen:
                cur.append(f)
                seen.add(f["name"])
    POLICY_VERSION = version
    stamp = now().isoformat(timespec="seconds")
    updated_cases = []
    for x in allcases(db):
        if x["status"] in ("Closed", "Resolved"):
            continue
        cid = x["category"]
        if cid in changes or cid in schema_add:
            c = cats[cid]
            x["dept"] = c["responsible_department_id"]
            x["assignee"] = c["default_assignee"]
            x["sla"] = int(c["sla_days"])
            # Recalculate deadline from ORIGINAL submission date!
            x["due"] = (datetime.fromisoformat(x["created"]) + timedelta(days=x["sla"])).isoformat()
            x["policy_version"] = version
            extra = x.setdefault("extra_fields", {})
            missing = [
                f["name"]
                for f in SCHEMA_ADDITIONS.get(cid, [])
                if f.get("required") and not extra.get(f["name"])
            ]
            x["missing_fields"] = missing
            save(db, x)
            log(
                db,
                x,
                "Policy · live update",
                f"{version} applied • dept={x['dept']} • SLA={x['sla']}d from original date • missing={missing or 'none'}",
                OFF,
                f"LIVE_POLICY_{version}",
            )
            dispatch(
                db,
                x,
                f"Policy {version}: dept {deps[x['dept']]['department_name']}, SLA {x['sla']}d"
                + (f", please provide: {', '.join(missing)}" if missing else ""),
                OFF,
                False,
            )
            updated_cases.append(x["id"])
    summary = (
        f"Updated {list(changes.keys()) or 'none'}; schema {list(schema_add.keys()) or 'none'}; "
        f"{len(updated_cases)} open case(s) migrated."
    )
    db.execute(
        "INSERT INTO policy_versions(version,applied_at,payload,summary) VALUES(?,?,?,?)",
        (version, stamp, json.dumps(payload), summary),
    )
    return dict(
        ok=True,
        version=version,
        idempotent_skip=False,
        updated_cases=updated_cases,
        summary=summary,
        applied_at=stamp,
    )


def list_tasks(db, gid=""):
    if gid:
        rows = db.execute(
            "SELECT * FROM tasks WHERE grievance_id=? ORDER BY rowid ASC", (gid,)
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM tasks ORDER BY rowid DESC LIMIT 200").fetchall()
    status_by_id = {
        r["task_id"]: r["status"]
        for r in db.execute("SELECT task_id, status FROM tasks").fetchall()
    }
    out = []
    for r in rows:
        d = dict(r)
        d["transfer_history"] = json.loads(d["transfer_history"] or "[]")
        dep_id = d["depends_on"]
        d["blocked"] = bool(dep_id and status_by_id.get(dep_id) != "Completed")
        d["readiness"] = (
            "Completed"
            if d["status"] == "Completed"
            else ("Loop blocked · Senior Officer" if d["loop_blocked"] else ("Blocked by " + dep_id if d["blocked"] else "Ready"))
        )
        out.append(d)
    return out


def list_evidence(db, gid=""):
    if gid:
        rows = db.execute(
            "SELECT * FROM evidence WHERE grievance_id=? ORDER BY rowid DESC", (gid,)
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM evidence ORDER BY rowid DESC LIMIT 100").fetchall()
    return [
        dict(
            ev_id=r["ev_id"],
            grievance_id=r["grievance_id"],
            created=r["created"],
            before_hash=r["before_hash"],
            after_hash=r["after_hash"],
            **json.loads(r["result_json"]),
        )
        for r in rows
    ]


def run_silent_reminders(db, remind_after_hours=24):
    """Ext 05: Send reminders to silent citizens; NEVER auto-close on silence."""
    reminded = []
    flagged = []
    for x in allcases(db):
        if x["status"] != "Resolved":
            continue
        age_hours = (now() - datetime.fromisoformat(x["created"])).total_seconds() / 3600
        if age_hours >= remind_after_hours or remind_after_hours == 0:
            x["reminders_sent"] = int(x.get("reminders_sent", 0)) + 1
            msg = f"Reminder #{x['reminders_sent']}: Please confirm or dispute the proposed resolution for {x['id']}. Silence is NOT treated as agreement."
            log(db, x, "Reminder · silent citizen", msg, AI, "SILENCE_NOT_CONSENT")
            dispatch(db, x, msg, AI, False)
            reminded.append(x["id"])
            if x.get("priority") in ("HIGH", "CRITICAL") and x["reminders_sent"] >= 1:
                x["alert"] = "Awaiting citizen reply (urgent)"
                x["manual"] = True
                flagged.append(x["id"])
                save(db, x)
    return dict(ok=True, reminded=reminded, flagged_urgent=flagged)


def resolve_actor(pin="", bearer=""):
    """Return authenticated user dict {sub, role, name, dept} or None."""
    if bearer:
        u = auth.verify_token(bearer)
        if u:
            return u
    if (
        not os.getenv("DISABLE_LEGACY_PIN")
        and pin
        and PIN
        and secrets.compare_digest(pin.encode(), PIN.encode())
    ):
        return {"sub": "demo-pin", "role": "admin", "name": "Demo Admin (PIN)", "dept": ""}
    return None


def export_cases_payload(db, fmt="json"):
    """Privacy-safe analytics export (strips raw protected descriptions)."""
    rows = []
    for x in allcases(db):
        rows.append(
            dict(
                id=x["id"],
                created=x.get("created", ""),
                due=x.get("due", ""),
                taluka=x.get("town", ""),
                category_id=x.get("category", ""),
                category=cats.get(x.get("category", ""), {}).get("subcategory", ""),
                department_id=x.get("dept", ""),
                status=x.get("status", ""),
                priority=x.get("priority", ""),
                sla_days=x.get("sla", ""),
                confidence=x.get("confidence", ""),
                protected=bool(x.get("protected")),
                policy_version=x.get("policy_version", "V1"),
                escalation_owner=x.get("esc_owner", "Duty Officer"),
                alert=x.get("alert", ""),
                group_id=x.get("group", ""),
                work_order_id=x.get("work_order_id", ""),
                reminders_sent=x.get("reminders_sent", 0),
                description="Withheld (protected)" if x.get("protected") else x.get("description", ""),
            )
        )
    if fmt == "csv":
        buf = io.StringIO()
        fields = list(rows[0].keys()) if rows else [
            "id", "created", "due", "taluka", "category_id", "category", "department_id",
            "status", "priority", "sla_days", "confidence", "protected", "policy_version",
            "escalation_owner", "alert", "group_id", "work_order_id", "reminders_sent", "description",
        ]
        w = csv.DictWriter(buf, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
        return buf.getvalue().encode("utf-8"), "text/csv"
    return json.dumps(rows, indent=2).encode("utf-8"), "application/json"


def api(db, path, p, pin, bearer=""):
    global _CLOCK_OFFSET_HOURS
    user = resolve_actor(pin, bearer)
    officer = user is not None
    if path == "auth/login":
        username = str(p.get("username", "")).strip().lower()
        password = str(p.get("password", ""))
        row = db.execute(
            "SELECT username, password_hash, role, full_name, department_id, active FROM users WHERE username=?",
            (username,),
        ).fetchone()
        check(
            row is not None and row["active"] == 1 and auth.verify_password(password, row["password_hash"]),
            "Invalid username or password.",
        )
        token = auth.issue_token(row["username"], row["role"], row["full_name"], row["department_id"])
        return dict(
            token=token,
            username=row["username"],
            role=row["role"],
            full_name=row["full_name"],
            department_id=row["department_id"],
            expires_in=auth.SESSION_TTL_SECONDS,
        )
    if path == "auth/me":
        check(officer, "Authentication required.")
        return dict(user=user)
    if path == "users":
        check(auth.has_role(user, "admin"), "Admin access required.")
        return [
            dict(r)
            for r in db.execute(
                "SELECT username, role, full_name, department_id, active, created_at FROM users ORDER BY username"
            ).fetchall()
        ]
    if path == "config":
        return dict(
            cats=cats,
            deps=deps,
            towns=towns,
            aliases=aliases,
            count=len(history),
            llm_enabled=llm.configured(),
            llm_model=llm.model_name() if llm.configured() else "local-only",
            policy_version=POLICY_VERSION,
            schema_additions=SCHEMA_ADDITIONS,
            clock_offset_hours=_CLOCK_OFFSET_HOURS,
            simulated_now=now().isoformat(timespec="seconds"),
        )
    if path == "draft":
        x = analyse(db, p, "D-" + secrets.token_hex(4))
        missing = []
        if not x["town"]:
            missing.append("taluka")
        if x["confidence"] == 0 or (not p.get("category") and x["confidence"] < 70):
            missing.append("category")
        extra_in = p.get("extra_fields") or {}
        for f in SCHEMA_ADDITIONS.get(x["category"], []):
            if f.get("required") and not str(extra_in.get(f["name"], "")).strip():
                missing.append(f["name"])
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
        out["injection_flags"] = x.get("injection_flags", [])
        out["extra_schema"] = SCHEMA_ADDITIONS.get(x["category"], [])
        out["policy_version"] = POLICY_VERSION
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
    if path == "grievances/supplement":
        r = db.execute("SELECT * FROM tickets WHERE id=?", (p.get("id"),)).fetchone()
        check(
            r and (officer or secrets.compare_digest(r["secret"].encode(), p.get("secret", "").encode())),
            "Check the reference and private code.",
        )
        x = json.loads(r["data"])
        supplied = p.get("extra_fields") or {}
        extra = x.setdefault("extra_fields", {})
        for k, v in supplied.items():
            if str(v).strip():
                extra[str(k)[:40]] = str(v).strip()[:200]
        x["missing_fields"] = [
            f["name"]
            for f in SCHEMA_ADDITIONS.get(x["category"], [])
            if f.get("required") and not extra.get(f["name"])
        ]
        log(db, x, "Supplement · citizen info", f"Added fields: {list(supplied.keys())}", "CITIZEN")
        dispatch(db, x, "Citizen supplied requested details", "CITIZEN", False)
        return {"ok": True, "missing_fields": x["missing_fields"], "extra_fields": extra}
    if path == "policy":
        check(officer, "Incorrect officer PIN.")
        applied = [
            dict(r) for r in db.execute("SELECT version, applied_at, summary FROM policy_versions ORDER BY rowid ASC")
        ]
        return dict(
            current_version=POLICY_VERSION,
            schema_additions=SCHEMA_ADDITIONS,
            applied=applied,
            presets=ext.PRESET_UPDATES,
        )
    if path == "policy/apply":
        check(officer, "Incorrect officer PIN.")
        preset = p.get("preset")
        if preset:
            check(preset in ext.PRESET_UPDATES, "Unknown preset.")
            payload = ext.PRESET_UPDATES[preset]
        else:
            payload = p.get("payload", p)
        return apply_policy_update(db, payload)
    if path == "hotspots":
        check(officer, "Incorrect officer PIN.")
        return ext.analyze_hotspots(list(history.values()), allcases(db), cats)
    if path == "tasks":
        check(officer, "Incorrect officer PIN.")
        if p.get("preset") == "burst_pipe" and p.get("grievance_id"):
            gid = p["grievance_id"]
            r = db.execute("SELECT data FROM tickets WHERE id=?", (gid,)).fetchone()
            check(r is not None, "Grievance not found.")
            due_base = now()
            t1 = "TSK-" + secrets.token_hex(3).upper()
            t2 = "TSK-" + secrets.token_hex(3).upper()
            t3 = "TSK-" + secrets.token_hex(3).upper()
            items = [
                (t1, gid, "Repair burst water pipeline", "D003", "", (due_base + timedelta(days=2)).isoformat(), "Open"),
                (t2, gid, "Inspect damaged streetlight (parallel)", "D005", "", (due_base + timedelta(days=2)).isoformat(), "Open"),
                (t3, gid, "Restore road surface (after pipe fix)", "D001", t1, (due_base + timedelta(days=4)).isoformat(), "Open"),
            ]
            db.executemany(
                "INSERT INTO tasks(task_id,grievance_id,title,owner_dept,depends_on,deadline,status) VALUES(?,?,?,?,?,?,?)",
                items,
            )
            x = json.loads(r[0])
            log(db, x, "Tasks · dependency chain", f"Created {t1} (Water), {t2} (Power parallel), {t3} (Road blocked by {t1})", OFF, "TASK_DEPENDENCY_GRAPH")
            return {"ok": True, "tasks": list_tasks(db, gid)}
        if p.get("grievance_id") and p.get("title"):
            gid = p["grievance_id"]
            r = db.execute("SELECT data FROM tickets WHERE id=?", (gid,)).fetchone()
            check(r is not None, "Grievance not found.")
            dept = p.get("owner_dept") or "D001"
            check(dept in deps, "Invalid owner_dept.")
            tid = "TSK-" + secrets.token_hex(3).upper()
            dep_on = str(p.get("depends_on", "")).strip()
            dl = (now() + timedelta(days=max(1, int(p.get("sla_days") or 2)))).isoformat()
            db.execute(
                "INSERT INTO tasks(task_id,grievance_id,title,owner_dept,depends_on,deadline,status) VALUES(?,?,?,?,?,?,?)",
                (tid, gid, str(p["title"]).strip()[:140], dept, dep_on, dl, "Open"),
            )
            x = json.loads(r[0])
            log(db, x, "Task · create", f"{tid} • {p['title']} • dept={dept} • depends_on={dep_on or 'none'}", OFF, "TASK_DEPENDENCY_GRAPH")
            return {"ok": True, "task_id": tid, "tasks": list_tasks(db, gid)}
        return list_tasks(db, p.get("grievance_id", ""))
    if path == "tasks/action":
        check(officer, "Incorrect officer PIN.")
        tid = p.get("task_id", "")
        row = db.execute("SELECT * FROM tasks WHERE task_id=?", (tid,)).fetchone()
        check(row is not None, "Task not found.")
        t = dict(row)
        t["transfer_history"] = json.loads(t["transfer_history"] or "[]")
        x = json.loads(db.execute("SELECT data FROM tickets WHERE id=?", (t["grievance_id"],)).fetchone()[0])
        act_name = p.get("action")
        if act_name in ("Start", "Complete"):
            if t["depends_on"]:
                dep_row = db.execute("SELECT status FROM tasks WHERE task_id=?", (t["depends_on"],)).fetchone()
                check(dep_row and dep_row["status"] == "Completed", f"Blocked until {t['depends_on']} is completed.")
            new_st = "In progress" if act_name == "Start" else "Completed"
            db.execute("UPDATE tasks SET status=? WHERE task_id=?", (new_st, tid))
            log(db, x, f"Task · {act_name.lower()}", f"{tid} → {new_st}", OFF, "TASK_DEPENDENCY_GRAPH")
            return {"ok": True, "status": new_st}
        if act_name == "Transfer":
            target = p.get("to_dept", "")
            check(target in deps, "Invalid target department.")
            check(target != t["owner_dept"], "Already owned by this department.")
            visited = {h["from_dept"] for h in t["transfer_history"]} | {h["to_dept"] for h in t["transfer_history"]}
            stamp = now().isoformat(timespec="seconds")
            t["transfer_history"].append(dict(time=stamp, from_dept=t["owner_dept"], to_dept=target, reason=str(p.get("reason", ""))[:120]))
            loop_hit = target in visited
            new_count = int(t["transfer_count"]) + 1
            if loop_hit:
                db.execute(
                    "UPDATE tasks SET owner_dept=?, status='Escalated', transfer_count=?, transfer_history=?, loop_blocked=1 WHERE task_id=?",
                    (t["owner_dept"], new_count, json.dumps(t["transfer_history"]), tid),
                )
                escalate_case(db, x, f"loop_{tid}_{new_count}", f"Hand-off loop detected on {tid} ({t['owner_dept']} ↔ {target}) — stopped transfers; Senior Officer assigned", OFF)
                return {"ok": True, "loop_blocked": True, "message": "Hand-off loop detected! Transfers stopped and escalated to Senior Officer."}
            db.execute(
                "UPDATE tasks SET owner_dept=?, transfer_count=?, transfer_history=? WHERE task_id=?",
                (target, new_count, json.dumps(t["transfer_history"]), tid),
            )
            log(db, x, "Task · transfer", f"{tid}: {t['owner_dept']} → {target}", OFF, "TASK_TRANSFER")
            return {"ok": True, "loop_blocked": False, "owner_dept": target}
        raise ValueError("Unknown task action.")
    if path == "evidence":
        check(officer, "Incorrect officer PIN.")
        if p.get("grievance_id") and (p.get("before_photo") or p.get("after_photo") or p.get("submit")):
            gid = p["grievance_id"]
            r = db.execute("SELECT data FROM tickets WHERE id=?", (gid,)).fetchone()
            check(r is not None, "Grievance not found.")
            x = json.loads(r[0])
            existing = {}
            for er in db.execute("SELECT grievance_id, before_hash, after_hash FROM evidence").fetchall():
                if er["before_hash"]:
                    existing[er["before_hash"]] = {"grievance_id": er["grievance_id"]}
                if er["after_hash"]:
                    existing[er["after_hash"]] = {"grievance_id": er["grievance_id"]}
            res = ext.analyze_evidence(
                x,
                p.get("before_photo", ""),
                p.get("after_photo", ""),
                p.get("before_meta") or {},
                p.get("after_meta") or {},
                existing,
            )
            ev_id = "EV-" + secrets.token_hex(3).upper()
            stamp = now().isoformat(timespec="seconds")
            db.execute(
                "INSERT INTO evidence(ev_id,grievance_id,created,before_hash,after_hash,result_json) VALUES(?,?,?,?,?,?)",
                (ev_id, gid, stamp, res["before_hash"], res["after_hash"], json.dumps(res)),
            )
            if res["needs_human"]:
                x["manual"] = True
                x["alert"] = "Evidence review required"
                save(db, x)
            log(db, x, "Evidence · verify", f"{ev_id} • {res['verdict']}", AI, "ANTI_SPOOF_CHECK")
            return dict(ev_id=ev_id, grievance_id=gid, created=stamp, **res)
        return list_evidence(db, p.get("grievance_id", ""))
    if path == "reminders/run":
        check(officer, "Incorrect officer PIN.")
        hrs = float(p.get("after_hours", 0))
        return run_silent_reminders(db, hrs)
    if path == "clock/advance":
        check(officer, "Incorrect officer PIN.")
        hrs = float(p.get("hours", 24))
        check(0 < hrs <= 24 * 60, "Advance hours must be 1–1440.")
        _CLOCK_OFFSET_HOURS += hrs
        db.execute(
            "INSERT INTO sim_state(key,val) VALUES('offset_hours',?) ON CONFLICT(key) DO UPDATE SET val=excluded.val",
            (str(_CLOCK_OFFSET_HOURS),),
        )
        escalated = []
        for x in allcases(db):
            before = x.get("esc_level", 0)
            monitor(db, x)
            if x.get("esc_level", 0) != before or x.get("alert") == "Human intervention required":
                escalated.append(dict(id=x["id"], level=x.get("esc_owner"), alert=x.get("alert")))
        return dict(
            ok=True,
            clock_offset_hours=_CLOCK_OFFSET_HOURS,
            simulated_now=now().isoformat(timespec="seconds"),
            escalated=escalated,
        )
    if path == "clock/reset":
        check(officer, "Incorrect officer PIN.")
        _CLOCK_OFFSET_HOURS = 0.0
        db.execute("DELETE FROM sim_state WHERE key='offset_hours'")
        return dict(ok=True, clock_offset_hours=0.0, simulated_now=now().isoformat(timespec="seconds"))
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
        k: x.get(k)
        for k in (
            "id",
            "status",
            "dept",
            "due",
            "updates",
            "resolution",
            "category",
            "town",
            "policy_version",
            "extra_fields",
            "missing_fields",
            "esc_level",
            "esc_owner",
            "esc_history",
            "reminders_sent",
            "alert",
        )
    }


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, mime="application/json", code=200, extra_headers=None):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Permissions-Policy", "microphone=(self)")
        if extra_headers:
            for hk, hv in extra_headers.items():
                self.send_header(hk, hv)
        self.end_headers()
        self.wfile.write(body)

    def _bearer(self):
        h = self.headers.get("Authorization", "")
        return h[7:].strip() if h.startswith("Bearer ") else ""

    def current_user(self):
        return resolve_actor(self.headers.get("X-Pin", ""), self._bearer())

    def is_officer(self):
        return self.current_user() is not None

    def _rate_ok(self):
        ip = self.client_address[0] if self.client_address else "unknown"
        if not LIMITER.allow(ip):
            self.reply(json.dumps({"error": "Too many requests. Please wait a minute."}).encode(), code=429)
            return False
        return True

    def do_GET(self):
        parsed = urlparse(self.path)
        route = parsed.path
        if route == "/healthz":
            return self.reply(
                json.dumps(
                    dict(
                        status="ok",
                        service="nivaran",
                        policy_version=POLICY_VERSION,
                        llm_enabled=llm.configured(),
                        time=now().isoformat(timespec="seconds"),
                    )
                ).encode()
            )
        files = {
            "/": ("index.html", "text/html"),
            "/ui.js": ("ui.js", "text/javascript"),
            "/style.css": ("style.css", "text/css"),
        }
        if route in files:
            f, m = files[route]
            return self.reply(Path(f).read_bytes(), m)
        if not self._rate_ok():
            return
        try:
            if route == "/api/export":
                u = self.current_user()
                check(auth.has_role(u, "supervisor"), "Supervisor or Admin access required.")
                qs = parse_qs(parsed.query)
                fmt = (qs.get("format", ["csv"])[0] or "csv").lower()
                check(fmt in ("csv", "json"), "Use format=csv or format=json.")
                with connect() as db:
                    body, mime = export_cases_payload(db, fmt)
                return self.reply(
                    body,
                    mime,
                    extra_headers={"Content-Disposition": f'attachment; filename="nivaran_report.{fmt}"'},
                )
            if route == "/api/users":
                u = self.current_user()
                check(auth.has_role(u, "admin"), "Admin access required.")
                with connect() as db:
                    rows = [
                        dict(r)
                        for r in db.execute(
                            "SELECT username, role, full_name, department_id, active, created_at FROM users ORDER BY username"
                        ).fetchall()
                    ]
                return self.reply(json.dumps(rows).encode())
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
            if route == "/api/hotspots":
                check(self.is_officer(), "Incorrect officer PIN.")
                with connect() as db:
                    return self.reply(
                        json.dumps(
                            ext.analyze_hotspots(list(history.values()), allcases(db), cats)
                        ).encode()
                    )
            if route == "/api/policy":
                check(self.is_officer(), "Incorrect officer PIN.")
                with connect() as db:
                    applied = [
                        dict(r)
                        for r in db.execute(
                            "SELECT version, applied_at, summary FROM policy_versions ORDER BY rowid ASC"
                        )
                    ]
                return self.reply(
                    json.dumps(
                        dict(
                            current_version=POLICY_VERSION,
                            schema_additions=SCHEMA_ADDITIONS,
                            applied=applied,
                            presets=ext.PRESET_UPDATES,
                        )
                    ).encode()
                )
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
        if not self._rate_ok():
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            max_body = 2_500_000 if self.path.startswith("/api/evidence") else 16000
            check(
                0 < n <= max_body and self.headers.get_content_type() == "application/json"
            )
            p = json.loads(self.rfile.read(n))
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                result = api(
                    db,
                    self.path.removeprefix("/api/"),
                    p,
                    self.headers.get("X-Pin", ""),
                    self._bearer(),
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
