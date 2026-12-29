"""Opt-in export of structured audit metadata to Langfuse v4 (OTLP/HTTP JSON).

Zero external dependencies (Python stdlib only).
Loads LANGFUSE_BASE_URL / LANGFUSE_HOST, LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY
from environment or local .env.
"""

import base64
import json
import os
import sqlite3
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from extensions import redact_pii

os.chdir(Path(__file__).resolve().parent)
try:
    from llm import load_dotenv
    load_dotenv(".env")
except Exception:
    pass


def _nanos(iso_stamp):
    try:
        dt = datetime.fromisoformat(iso_stamp)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1_000_000_000)
    except ValueError:
        return int(time.time() * 1_000_000_000)


def _attr(key, val):
    if val is None:
        return None
    if isinstance(val, bool):
        return {"key": key, "value": {"boolValue": val}}
    if isinstance(val, int):
        return {"key": key, "value": {"intValue": str(val)}}
    return {"key": key, "value": {"stringValue": str(val)}}


def batch(rows):
    """Build OTLP/HTTP JSON trace payload from Nivaran audit event rows."""
    spans = []
    for r in rows:
        ref = r["ref"]
        tid = uuid.uuid5(uuid.NAMESPACE_URL, "nivaran/" + ref).hex
        sid = uuid.uuid5(uuid.NAMESPACE_URL, tid + ":" + str(r["seq"])).hex[:16]
        start_ns = _nanos(r["timestamp"])
        end_ns = start_ns + 15_000_000  # 15ms visual span width
        keys = r.keys() if hasattr(r, "keys") else r
        policy_rule = r["policy_rule"] if "policy_rule" in keys else ""
        attrs = [
            _attr("langfuse.trace.name", "Nivaran " + ref),
            _attr("langfuse.observation.type", "span"),
            _attr("langfuse.observation.output", redact_pii(r["reasoning"])),
            _attr("nivaran.ref", ref),
            _attr("nivaran.actor", r["actor"]),
            _attr("nivaran.model", r["model"]),
            _attr("nivaran.confidence", r["confidence"]),
            _attr("nivaran.policy_rule", policy_rule),
        ]
        spans.append(
            {
                "traceId": tid,
                "spanId": sid,
                "name": r["tool"],
                "kind": 1,
                "startTimeUnixNano": str(start_ns),
                "endTimeUnixNano": str(end_ns),
                "attributes": [a for a in attrs if a is not None],
                "status": {"code": 1},
            }
        )
    return {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [
                        _attr("service.name", "nivaran-hackfusion"),
                    ]
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "nivaran.audit", "version": "1.0"},
                        "spans": spans,
                    }
                ],
            }
        ]
    }


def _headers(pk, sk):
    hdr = {
        "Content-Type": "application/json",
        "x-langfuse-ingestion-version": "4",
        "User-Agent": "Nivaran-HackFusion/1.0",
    }
    if pk.startswith("pk-lf-"):
        token = base64.b64encode((pk + ":" + sk).encode()).decode()
        hdr["Authorization"] = "Basic " + token
    else:
        # Langfuse v4 project-id + secret key Bearer auth
        hdr["Authorization"] = "Bearer " + sk
        hdr["langfuse-project-id"] = pk
    return hdr


def export_once(db, root, pk, sk, limit=50):
    rows = db.execute(
        "SELECT * FROM events WHERE seq NOT IN (SELECT seq FROM exported) ORDER BY seq LIMIT ?",
        (limit,),
    ).fetchall()
    if not rows:
        return 0
    req = urllib.request.Request(
        root + "/api/public/otel/v1/traces",
        json.dumps(batch(rows)).encode("utf-8"),
        _headers(pk, sk),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as res:
        if not (200 <= res.status < 300):
            raise RuntimeError(f"Unexpected HTTP {res.status}")
    with db:
        db.executemany("INSERT INTO exported VALUES(?)", [(r["seq"],) for r in rows])
    return len(rows)


if __name__ == "__main__":
    root = (
        os.environ.get("LANGFUSE_HOST") or os.environ.get("LANGFUSE_BASE_URL") or ""
    ).rstrip("/")
    if not root.startswith("https://"):
        raise SystemExit("Use your HTTPS Langfuse host (LANGFUSE_BASE_URL).")
    pk = os.environ["LANGFUSE_PUBLIC_KEY"].strip()
    sk = os.environ["LANGFUSE_SECRET_KEY"].strip()
    db = sqlite3.connect(os.getenv("NIVARAN_DB", "local.sqlite"))
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE IF NOT EXISTS exported(seq INTEGER PRIMARY KEY)")
    print("Langfuse OTEL exporter started →", root)
    while True:
        n = export_once(db, root, pk, sk)
        if n:
            print("Exported", n, "events")
        time.sleep(5)
