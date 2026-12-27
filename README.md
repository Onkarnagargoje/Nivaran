# Nivaran • HackFusion 4.0

Intelligent, proactive, multi-agent grievance redressal prototype for the **Nanded district** scenario ([HackFusion 4.0 Problem Statement](https://hackfusion.in/problem-statement)). All departments, contacts, historical cases and deadlines are **synthetic** demonstration data only. Use fictional text only — this service cannot deliver emergency help or contact real officials.

## Quick Start (Windows / macOS / Linux)

1. Install **Python 3.10+** (no `pip` packages required — uses Python stdlib + SQLite + Vanilla HTML/CSS/JS).
2. *(Optional)* Copy [.env.example](.env.example) to `.env` and add your API keys:
   - `GEMINI_API_KEY` — enables **Gemini (`gemini-3.5-flash-lite`)** advisory classification & summaries for unseen/colloquial complaints (Marathi, Hindi, English, Hinglish). Leaves `policy gates` strictly enforced by the Category Master CSV. Runs 100% offline with local fallback if blank.
   - `LANGFUSE_BASE_URL`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` — enables live **Langfuse v4 OpenTelemetry** trace export.
   - `OFFICER_PIN` — overrides the default demo PIN (**`4826`**).
3. Launch the app:
   - **Windows:** double-click `Start.bat` or run `py -3 app.py`
   - **Linux/macOS:** `python3 app.py`
   - Open `http://127.0.0.1:8765`
4. *(Optional)* Launch the **read-only trace viewer** in a second terminal:
   - `py -3 judge.py` → `http://127.0.0.1:8766` (auto-refreshes every 10s, zero secrets or raw complaint text).
5. *(Optional)* Stream structured audit events to **Langfuse Cloud v4**:
   - `py -3 trace_export.py`

> मराठीत तक्रार करण्यासाठी **Report** वर **मराठी** निवडा. तालुक्याचं नाव आणि समस्या लिहा किंवा बोला. तपशील तपासा, प्रकार निवडा आणि तक्रार पाठवा. क्रमांक आणि गुप्त कोड जपून ठेवा. **Track** मध्ये दोन्ही वापरा.

## The 6 Agentic Capabilities

| # | Capability | How Nivaran implements it |
|---|---|---|
| 01 | **Conversational Intake** | English, Marathi, Hindi & Hinglish text + Web Speech voice intake. Extracts category, taluka, urgency & missing details with a citizen confirmation gate before submission. |
| 02 | **Safety & Policy Gate** | Reads `grievance_category_master.csv` as the single source of truth (`sensitive`, `identity_hiding`, `auto_resolution_allowed`, `sla_days`). Sensitive cases are **never auto-closed**, raw text is withheld, and closing requires human confirmation. |
| 03 | **Case Memory (RAG)** | 30-dim TF-IDF centroid + multilingual keyword cues (`terms.txt`) over 800 synthetic historical cases, returning top-3 precedents (cosine > 0.15) plus searchable **History RAG** tab. Optional Gemini advisory fallback (`llm.py`) handles unseen phrasing. |
| 04 | **Duplicate Detection & Grouping** | Same category + taluka + open + ≤7 days + cosine ≥ 0.78 flags duplicate candidates for officer confirmation (`INC-...`). Every grievance keeps its own `NV-...` ID and timeline — zero silent drops. |
| 05 | **Predictive SLA Escalation** | Compares historical resolution durations against configured `sla_days`. 30-second background monitor fires alerts for `Overdue`, `Due soon`, `Repeat reports` (≥2), and `High delay risk` (≥45%). |
| 06 | **Autonomous Action & Tool Use** | Creates mock work orders (`WO-...`), assigns departments/assignees, triggers mock webhooks & simulated WhatsApp inbox updates (`outbox`), and supports citizen **Confirm** / **Dispute** (auto-reopens as `Reopened`). |

## Responsible AI & Security Controls

- No automated rejection, legal liability determination, or auto-closure of sensitive/identity-hiding cases.
- Holistic priority (`LOW` / `MEDIUM` / `HIGH` / `CRITICAL`) combining category default, urgency, and affected population — not raw submission count.
- Protected cases discard raw descriptions (`Withheld • confidential review`).
- Every AI decision logs `actor` (`AI_SYSTEM` / `HUMAN_OFFICER` / `CITIZEN`), `model`, `confidence`, `timestamp`, `tool`, `reasoning`, and `policy_rule`.
- `.env` and `*.sqlite*` are excluded in `.gitignore`. Local demo PIN and tracking secrets are prototype controls only — not for production or real PII.

## Mock Backend REST API

Officer endpoints require the `X-Pin: <OFFICER_PIN>` header.

| Method & Route | Auth | Purpose |
|---|---|---|
| `GET /api/categories` | Public | Read all 30 Category Master rows and policy flags |
| `GET /api/departments` | Public | Read all 20 Department Directory rows & mock webhooks |
| `GET /api/grievances/history?q=...&category=...&limit=15` | Public | Search synthetic historical cases (RAG) |
| `POST /api/draft` | Public | Analyze complaint, return suggestion, `missing`, `policy_flags`, `evidence`, `llm_summary` |
| `POST /api/grievances` | Public | Submit confirmed grievance; returns `id` and private `secret` |
| `POST /api/track` | Secret | Retrieve private timeline for a grievance |
| `POST /api/action` | Secret / Officer | Citizen `Confirm` / `Dispute`, or officer `Start` / `Escalate` / `Assign` / `Resolve` / `Group` |
| `PATCH /api/grievances/{id}/assign` | Officer | Reassign `department_id` and assignee with audit event |
| `PATCH /api/grievances/{id}/status` | Officer | Update status (sensitive `Closed` requires `human_confirmed: true`) |
| `GET /api/work-orders` | Officer | List generated mock department work orders |
| `POST /api/work-orders` | Officer | Create a mock work order for an existing grievance |
| `GET /api/stats` | Officer | Dashboard KPIs (total, open, human review, sensitive, duplicates, alerts) |
| `GET /api/audit-logs` | Officer | Latest 500 structured audit trace events |
| `POST /api/queue`, `POST /api/outbox` | Officer | Officer queue and simulated WhatsApp/webhook dispatch log |

## Mandatory Demo Walkthrough (2–5 min)

1. **Routine auto-resolved case:** Report → **Certificate** → Review draft → Confirm & submit (`C013` record check registers `RC-NV-...`). In **Track**, test **Dispute & reopen** or **Confirm resolution**.
2. **Sensitive case (human review):** Report → **मराठी** → **सुरक्षा** → Submit. Open **Officer desk** (`4826`) to confirm it stays in **Human review** with raw text withheld.
3. **Duplicate & SLA alert + unseen LLM:** Submit the **Potholes** sample 3 times in Loha → click **Link incident** (`INC-...`). Try an unseen Hinglish complaint like `"Paani yena gely"` to see **Gemini (`gemini-3.5-flash-lite`)** classify it (`C004`) with an AI summary. Inspect **Work orders**, **History RAG**, **Traces**, `http://127.0.0.1:8766`, and your live **Langfuse** dashboard.

## Testing

```bash
py -3 -m unittest -v
```

Covers dataset validation, access control, sensitive policy enforcement, citizen confirm/dispute loop, duplicate grouping, work orders, RAG history search, stats, and `policy_rule` audit logging.

## Observability

- **Local Traces UI:** Officer PIN → **Traces** tab (`http://127.0.0.1:8765`).
- **Read-only Viewer:** `py -3 judge.py` (`http://127.0.0.1:8766`) — exposes latest 250 audit metadata rows only.
- **Langfuse v4 (OTLP/HTTP JSON):** `py -3 trace_export.py` sends spans to `/api/public/otel/v1/traces` with `x-langfuse-ingestion-version: 4`. Share only approved synthetic traces publicly for judging.
