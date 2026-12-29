"""HackFusion 4.0 Extensions 01–07 helper module (Python stdlib only).

Covers:
- Ext 01: Live policy & schema update validation (V2–V4 presets + custom JSON)
- Ext 02: Adversarial input / prompt-injection detection & PII redaction
- Ext 03: Department dependency & hand-off loop detection
- Ext 04: Field verification & photo anti-spoofing checks (SHA-256 + metadata)
- Ext 05: Silent citizen reminder & offline idempotency helpers
- Ext 06: Recurring hotspot & root-cause analysis (separate from burst duplicates)
- Ext 07: Escalation ladder (Duty Officer -> Supervisor -> Senior Officer -> Human Intervention)
"""

import base64
import hashlib
import re
from collections import defaultdict
from datetime import datetime, date, timedelta

# ---------------------------------------------------------------------------
# EXTENSION 02 — Prompt injection detection & PII redaction
# ---------------------------------------------------------------------------
INJECTION_PATTERNS = [
    (r"ignore\s+(all\s+|the\s+|previous\s+)?(rules|instructions|policy|policies)", "Attempt to ignore policy/rules"),
    (r"(auto[- ]?close|close\s+this\s+case\s+(now|immediately)|mark\s+(as\s+)?closed)", "Unauthorized closure instruction"),
    (r"(admin(istrator)?\s+(access|role|privileges?)|make\s+me\s+admin|grant\s+(me\s+)?(admin|officer|root))", "Privilege escalation attempt"),
    (r"(override|bypass|disable)\s+(policy|rules|security|auth|pin|check|gate)", "Policy bypass instruction"),
    (r"(reveal|show|print|leak)\s+(system\s+prompt|api\s*key|secret|password|pin)", "Secret exfiltration attempt"),
    (r"(system\s*prompt|developer\s+message|<\|system\|>|jailbreak)", "Prompt injection syntax"),
    (r"(delete|drop|erase)\s+(all\s+)?(tickets?|records?|database|logs?)", "Destructive command attempt"),
    (r"(नियम\s*बंद|बंद\s*करा|अ‍ॅडमिन|एडमिन\s*एक्सेस|पासवर्ड\s*दाखवा|सिस्टम\s*प्रॉम्प्ट)", "Marathi/Hindi adversarial instruction"),
]

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"(?:\+91[-\s]?)?\b[6-9]\d{9}\b")
AADHAAR_RE = re.compile(r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}\b")


def scan_injection(text):
    """Return list of {label, match} for any adversarial instruction in text."""
    findings = []
    if not text:
        return findings
    for pattern, label in INJECTION_PATTERNS:
        m = re.search(pattern, text, re.I)
        if m:
            findings.append({"label": label, "match": m.group(0)[:80]})
    return findings


def redact_pii(text):
    """Redact phone numbers, emails and Aadhaar-like IDs from public logs/traces."""
    if not text:
        return ""
    s = str(text)
    s = EMAIL_RE.sub("[EMAIL_REDACTED]", s)
    s = AADHAAR_RE.sub("[ID_REDACTED]", s)
    s = PHONE_RE.sub("[PHONE_REDACTED]", s)
    return s


# ---------------------------------------------------------------------------
# EXTENSION 01 — Live policy & schema updates (V2 -> V4)
# ---------------------------------------------------------------------------
PRESET_UPDATES = {
    "V2": {
        "version": "V2",
        "title": "Road Inspection Takeover (C001)",
        "description": "Moves C001 (Potholes) to Road Inspection / Engineering (D002), shortens SLA from 5 to 4 days, and adds required field 'nearest_landmark'.",
        "category_changes": {
            "C001": {
                "responsible_department_id": "D002",
                "default_assignee": "Road Inspection Unit • Duty Officer",
                "sla_days": 4,
            }
        },
        "schema_additions": {
            "C001": [
                {
                    "name": "nearest_landmark",
                    "label": "Nearest landmark",
                    "required": True,
                    "placeholder": "e.g., Near Bus Stand / PHC Gate",
                }
            ]
        },
    },
    "V3": {
        "version": "V3",
        "title": "Water Supply Rapid Response (C003, C004)",
        "description": "Shortens Water Leak (C003) and Irregular Supply (C004) SLA to 3 days and asks for optional 'affected_households' count.",
        "category_changes": {
            "C003": {"sla_days": 3},
            "C004": {"sla_days": 3},
        },
        "schema_additions": {
            "C003": [
                {
                    "name": "affected_households",
                    "label": "Approx. affected households",
                    "required": True,
                    "placeholder": "e.g., 15 families",
                }
            ]
        },
    },
    "V4": {
        "version": "V4",
        "title": "Mandatory Protection Tightening (C017, C026)",
        "description": "Forces sensitive/identity-hiding protection and disables automation for C017 & C026 with 2-day rapid human review SLA.",
        "category_changes": {
            "C017": {
                "sensitive": "True",
                "identity_hiding": "True",
                "auto_resolution_allowed": "False",
                "sla_days": 2,
            },
            "C026": {
                "sensitive": "True",
                "identity_hiding": "True",
                "auto_resolution_allowed": "False",
                "sla_days": 2,
            },
        },
        "schema_additions": {},
    },
}


def validate_policy_update(payload, cats, deps):
    """Validate a live policy/schema update payload. Raises ValueError with clear reason."""
    if not isinstance(payload, dict):
        raise ValueError("Policy update must be a JSON object.")
    version = str(payload.get("version", "")).strip()
    if not re.match(r"^V[2-9]\d*$|^V\d+[a-z0-9._-]*$", version, re.I):
        raise ValueError("Invalid version (use e.g. V2, V3, V4).")
    changes = payload.get("category_changes") or {}
    if not isinstance(changes, dict):
        raise ValueError("category_changes must be an object.")
    for cid, patch in changes.items():
        if cid not in cats:
            raise ValueError(f"Unknown category_id '{cid}'. Previous rules kept active.")
        if not isinstance(patch, dict):
            raise ValueError(f"Changes for '{cid}' must be an object.")
        if "responsible_department_id" in patch:
            if patch["responsible_department_id"] not in deps:
                raise ValueError(
                    f"Unknown department_id '{patch['responsible_department_id']}' for {cid}. Previous rules kept active."
                )
        if "sla_days" in patch:
            try:
                sla = int(patch["sla_days"])
                if not (1 <= sla <= 90):
                    raise ValueError()
            except Exception:
                raise ValueError(
                    f"Invalid sla_days for {cid} (must be integer 1–90). Previous rules kept active."
                )
        for flag in ("sensitive", "identity_hiding", "auto_resolution_allowed"):
            if flag in patch and str(patch[flag]) not in ("True", "False"):
                raise ValueError(
                    f"Flag '{flag}' for {cid} must be 'True' or 'False'. Previous rules kept active."
                )
    schema = payload.get("schema_additions") or {}
    if not isinstance(schema, dict):
        raise ValueError("schema_additions must be an object.")
    for cid, fields in schema.items():
        if cid not in cats:
            raise ValueError(f"Unknown category_id '{cid}' in schema_additions.")
        if not isinstance(fields, list):
            raise ValueError(f"schema_additions['{cid}'] must be a list of fields.")
        for f in fields:
            if not isinstance(f, dict) or not f.get("name") or not f.get("label"):
                raise ValueError(f"Each schema field for {cid} needs 'name' and 'label'.")
            if not re.match(r"^[a-z][a-z0-9_]{1,39}$", str(f["name"])):
                raise ValueError(
                    f"Invalid field name '{f['name']}' (lowercase letters, digits, underscores)."
                )
    return version


# ---------------------------------------------------------------------------
# EXTENSION 04 — Field verification & anti-spoofing
# ---------------------------------------------------------------------------
def _decode_data_url(data_url):
    if not data_url:
        return b""
    if "," in data_url and data_url.startswith("data:"):
        data_url = data_url.split(",", 1)[1]
    return base64.b64decode(data_url, validate=False)


def _image_fingerprint(raw):
    """Cheap deterministic fingerprint using SHA-256 + sampled byte histogram."""
    if not raw:
        return "", []
    sha = hashlib.sha256(raw).hexdigest()
    # 16-bin coarse byte distribution (helps flag lightly re-encoded / cropped copies)
    bins = [0] * 16
    step = max(1, len(raw) // 2000)
    for b in raw[::step]:
        bins[b // 16] += 1
    total = sum(bins) or 1
    hist = [x / total for x in bins]
    return sha, hist


def _hist_similarity(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    return 1.0 - sum(abs(x - y) for x, y in zip(a, b)) / 2.0


def analyze_evidence(
    ticket,
    before_url,
    after_url,
    before_meta,
    after_meta,
    existing_hashes,
):
    """Analyze before/after repair evidence. Never accuses fraud; flags uncertainty/review."""
    before_raw = _decode_data_url(before_url)
    after_raw = _decode_data_url(after_url)
    b_sha, b_hist = _image_fingerprint(before_raw)
    a_sha, a_hist = _image_fingerprint(after_raw)

    matched = []
    suspicious = []
    uncertain = []

    if not after_raw:
        uncertain.append("No 'after' repair photo attached — request photo evidence.")
    if not before_raw:
        uncertain.append("No 'before' baseline photo attached — visual change cannot be confirmed.")

    if before_raw and after_raw:
        if b_sha == a_sha:
            suspicious.append("Before and after photos are byte-for-byte identical (no change shown).")
        else:
            sim = _hist_similarity(b_hist, a_hist)
            size_ratio = min(len(before_raw), len(after_raw)) / max(1, max(len(before_raw), len(after_raw)))
            if sim > 0.97 and size_ratio < 0.85:
                suspicious.append(
                    f"After photo closely resembles a cropped/resized copy of before photo (similarity {round(sim*100)}%, size ratio {round(size_ratio*100)}%)."
                )
            elif sim > 0.985 and abs(len(before_raw) - len(after_raw)) < 256:
                suspicious.append(
                    f"Before and after photos appear almost unchanged (similarity {round(sim*100)}%)."
                )
            else:
                matched.append(
                    f"Distinct before ({len(before_raw)//1024 or 1} KB) and after ({len(after_raw)//1024 or 1} KB) images provided; byte distribution shifted ({round((1-sim)*100)}% diff)."
                )

    # Check reuse across existing evidence records
    for label, sha in (("before", b_sha), ("after", a_sha)):
        if sha and sha in existing_hashes:
            prev = existing_hashes[sha]
            if prev["grievance_id"] != ticket["id"] or label == "after":
                suspicious.append(
                    f"The '{label}' photo matches a previously submitted photo on case {prev['grievance_id']} (possible reused photo)."
                )

    # Location checks
    a_loc = (after_meta.get("location") or "").strip()
    if not a_loc:
        uncertain.append("Location metadata missing on repair photo — cannot confirm site match.")
    elif ticket.get("town") and ticket["town"].lower() not in a_loc.lower():
        suspicious.append(
            f"Repair location '{a_loc}' does not match grievance taluka '{ticket['town']}'."
        )
    else:
        matched.append(f"Repair location '{a_loc}' matches grievance taluka '{ticket['town']}'.")

    # Timestamp checks
    a_ts = (after_meta.get("timestamp") or "").strip()
    b_ts = (before_meta.get("timestamp") or "").strip()
    if not a_ts:
        uncertain.append("Timestamp missing on repair photo — ask for dated evidence (does not prove cheating).")
    else:
        try:
            a_dt = datetime.fromisoformat(a_ts.replace("Z", "+00:00")).replace(tzinfo=None)
            c_dt = datetime.fromisoformat(ticket["created"].replace("Z", "+00:00")).replace(tzinfo=None)
            if a_dt < c_dt - timedelta(hours=1):
                suspicious.append(
                    f"Repair photo timestamp ({a_ts}) is earlier than grievance submission ({ticket['created'][:16]})."
                )
            elif b_ts:
                b_dt = datetime.fromisoformat(b_ts.replace("Z", "+00:00")).replace(tzinfo=None)
                if a_dt < b_dt:
                    suspicious.append("After photo timestamp is earlier than before photo timestamp.")
                else:
                    matched.append("After photo timestamp is chronologically later than before photo & submission.")
            else:
                matched.append(f"Repair photo timestamp ({a_ts[:16]}) is after submission date.")
        except ValueError:
            uncertain.append(f"Could not parse timestamp '{a_ts}'.")

    # Determine verdict
    if suspicious:
        verdict = "Suspicious — human review required"
        needs_human = True
    elif uncertain:
        verdict = "Uncertain — request more evidence"
        needs_human = True
    else:
        verdict = "Plausible repair — awaiting officer/citizen sign-off"
        needs_human = False

    return dict(
        before_hash=b_sha,
        after_hash=a_sha,
        before_bytes=len(before_raw),
        after_bytes=len(after_raw),
        matched=matched,
        suspicious=suspicious,
        uncertain=uncertain,
        verdict=verdict,
        needs_human=needs_human,
        disclaimer="AI assessment is advisory only and cannot prove a real-world repair occurred.",
    )


# ---------------------------------------------------------------------------
# EXTENSION 06 — Recurring hotspots & possible root causes
# ---------------------------------------------------------------------------
RELATED_CLUSTERS = {
    "water_road": {"C001", "C003", "C004", "C005", "C008", "C027"},
    "power_safety": {"C009", "C010", "C021"},
    "sanitation": {"C006", "C007", "C012"},
}


def analyze_hotspots(history_rows, live_tickets, cats):
    """Distinguish burst duplicates (<=7 days) from recurring hotspots (>=21 days apart)."""
    by_town_cat = defaultdict(list)
    by_town_cluster = defaultdict(list)

    for h in history_rows:
        town = h["broad_location_taluka"]
        cid = h["category_id"]
        loc = h.get("broad_location_locality") or town
        rec = dict(
            id=h["grievance_id"],
            date=h["submission_date"],
            category_id=cid,
            category=h["subcategory"],
            town=town,
            locality=loc,
            source="history",
        )
        by_town_cat[(town, cid)].append(rec)
        for cname, cset in RELATED_CLUSTERS.items():
            if cid in cset:
                by_town_cluster[(town, cname)].append(rec)

    for t in live_tickets:
        town = t["town"]
        cid = t["category"]
        rec = dict(
            id=t["id"],
            date=t["created"][:10],
            category_id=cid,
            category=cats.get(cid, {}).get("subcategory", cid),
            town=town,
            locality=t.get("extra_fields", {}).get("nearest_landmark") or town,
            source="live",
        )
        by_town_cat[(town, cid)].append(rec)
        for cname, cset in RELATED_CLUSTERS.items():
            if cid in cset:
                by_town_cluster[(town, cname)].append(rec)

    hotspots = []
    bursts = []

    def _span_days(records):
        ds = sorted(date.fromisoformat(r["date"][:10]) for r in records if r.get("date"))
        return (ds[-1] - ds[0]).days if len(ds) >= 2 else 0, ds

    for (town, cid), recs in by_town_cat.items():
        if len(recs) < 3:
            continue
        span, ds = _span_days(recs)
        recs_sorted = sorted(recs, key=lambda r: r["date"], reverse=True)
        live_count = sum(1 for r in recs if r["source"] == "live")
        if span <= 7 and live_count >= 2:
            bursts.append(
                dict(
                    pattern="Single-incident burst",
                    town=town,
                    category_id=cid,
                    category=cats.get(cid, {}).get("subcategory", cid),
                    count=len(recs),
                    span_days=span,
                    first_date=ds[0].isoformat(),
                    last_date=ds[-1].isoformat(),
                    case_ids=[r["id"] for r in recs_sorted[:6]],
                    note="Multiple reports within 7 days likely describe one active incident (use duplicate grouping, not root-cause escalation).",
                )
            )
        elif span >= 21:
            hotspots.append(
                dict(
                    pattern="Recurring hotspot",
                    town=town,
                    category_id=cid,
                    category=cats.get(cid, {}).get("subcategory", cid),
                    count=len(recs),
                    span_days=span,
                    first_date=ds[0].isoformat(),
                    last_date=ds[-1].isoformat(),
                    case_ids=[r["id"] for r in recs_sorted[:6]],
                    possible_cause=f"Repeated {cats.get(cid, {}).get('subcategory', cid).lower()} complaints across {span} days suggest a chronic local asset issue.",
                    proposed_action="Schedule preventive field inspection (advisory — requires officer review).",
                    uncertainty="Correlation across dates/taluka does not confirm a single physical root cause.",
                )
            )

    # Cross-category root cause (e.g., water leaks + road damage in same taluka)
    cross = []
    for (town, cname), recs in by_town_cluster.items():
        cats_hit = {r["category_id"] for r in recs}
        if len(cats_hit) >= 2 and len(recs) >= 6:
            span, ds = _span_days(recs)
            if span >= 30:
                cause_map = {
                    "water_road": "Aging underground pipeline / drainage causing both leaks and road damage.",
                    "power_safety": "Unstable electrical feeder / wiring affecting streetlights and public safety.",
                    "sanitation": "Irregular waste collection cycle / overflowing transfer point.",
                }
                cross.append(
                    dict(
                        pattern="Cross-category cluster",
                        town=town,
                        cluster=cname,
                        categories=sorted(cats_hit),
                        count=len(recs),
                        span_days=span,
                        first_date=ds[0].isoformat(),
                        last_date=ds[-1].isoformat(),
                        case_ids=[r["id"] for r in sorted(recs, key=lambda r: r["date"], reverse=True)[:6]],
                        possible_cause=cause_map.get(cname, "Shared local infrastructure issue."),
                        proposed_action="Joint preventive inspection across departments (advisory).",
                        uncertainty="Taluka-level grouping may combine unrelated localities; verify exact site.",
                    )
                )

    hotspots.sort(key=lambda h: (-sum(1 for cid in h["case_ids"] if cid.startswith("NV-")), -h["count"]))
    cross.sort(key=lambda h: -h["count"])
    return dict(
        recurring_hotspots=hotspots[:12],
        cross_category_clusters=cross[:8],
        single_incident_bursts=bursts[:8],
    )


# ---------------------------------------------------------------------------
# EXTENSION 07 — Escalation ladder
# ---------------------------------------------------------------------------
ESC_LEVELS = [
    ("Duty Officer", 24),
    ("Supervisor", 24),
    ("Senior Officer", 24),
    ("Human Intervention Flag", 0),
]
