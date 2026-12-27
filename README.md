# Nivaran • HackFusion 4.0

**Nivaran** is a smart, multilingual grievance redressal prototype built for the **Nanded district** scenario ([HackFusion 4.0 Problem Statement](https://hackfusion.in/problem-statement)).

Instead of a boring "submit a form and wait" website, Nivaran works like an **intelligent grievance officer**: it understands complaints in **English, Marathi, Hindi, and Hinglish** (text or voice), checks safety rules automatically, remembers past similar cases, spots duplicates, warns about possible delays before deadlines are missed, and creates department work orders — with **humans always in charge of sensitive cases**.

> **Important Note:** All data in this repo (30 categories, 20 departments, 800 past cases, contacts, deadlines) is **100% synthetic demo data**. Do not enter real personal information.

---

## How the Project Works (Simple Overview)

```mermaid
flowchart LR
    A["Citizen (Text / Voice)<br/>EN · मराठी · हिन्दी"] --> B["1. Intake Agent<br/>(Gemini + local rules)"]
    B --> C["2. Policy Agent<br/>(Category Master CSV)"]
    C --> D["3. Case Memory<br/>(800 Past Cases)"]
    D --> E["4. Duplicate Check<br/>(7 days + same taluka)"]
    E --> F["5. SLA Delay Alert<br/>(Due soon / Overdue)"]
    F --> G["6. Action Agent<br/>(Work Order + SQLite + Mock WhatsApp)"]
    G --> H["Officer Desk & Citizen Tracking"]
    G --> I["Langfuse / Judge Trace Viewer"]
```

In one line:
> **Citizen submits complaint → AI understands → checks safety rules → finds similar old cases → catches duplicates → predicts delays → sends to right department → records every step in SQLite & Langfuse.**

---

## The 6 Agents (What Each One Does)

These are not 6 separate apps — they are **6 automatic steps** inside Nivaran:

1. **Intake Agent (Understands the complaint):** Accepts messy human text or voice in English, Marathi, Hindi, or Hinglish. Finds the category, taluka, urgency, and asks the citizen if anything is missing (e.g., taluka). Uses **Gemini (`gemini-3.5-flash-lite`)** when local keyword confidence is low, and safely falls back offline if no API key is set.
2. **Policy Agent (Safety checker):** Reads `grievance_category_master.csv` as the **single source of truth**. If a case is marked **Sensitive** or **Identity-Hiding** (like harassment, threat, or confidential medical issues), AI **never auto-closes it** — it hides the raw text and sends it straight to **Human review**.
3. **Case Memory / RAG Agent (Checks past cases):** Searches **800 historical complaints** using topic vectors and cosine similarity to show the **top 3 similar past cases** as supporting evidence for officers.
4. **Duplicate Agent (Groups repeat issues):** If the same issue is reported in the same taluka within 7 days (similarity ≥ 78%), it suggests linking them into one incident (`INC-...`). **No complaint is ever silently deleted** — every citizen keeps their own `NV-...` ID and updates.
5. **SLA / Prediction Agent (Warns before delays):** Checks how often past cases in that category missed their deadline. A background monitor runs every 30 seconds and raises alerts: `High delay risk`, `Repeat reports`, `Due soon`, or `Overdue`.
6. **Action Agent (Gets work done):** Saves everything in SQLite, creates a mock **Work Order (`WO-...`)**, assigns the right department, sends simulated webhook + WhatsApp updates, and lets the citizen **Confirm** (close) or **Dispute** (auto-reopen).

---

## What Each File Does (Quick Guide for Teammates)

| File | What it does (in simple words) |
|---|---|
| `app.py` | **Backend server + REST API** (`http://127.0.0.1:8765`). Connects everything, handles login PIN, saves data to SQLite, runs the 30s delay monitor. |
| `engine.py` | **Local AI & rules brain.** TF-IDF vectors, cosine similarity over 800 past cases, duplicate check, priority & SLA risk math. |
| `llm.py` | **Optional Gemini helper.** Uses `GEMINI_API_KEY` from `.env` (or Grok/Groq) to understand unseen Hinglish/colloquial complaints. Works 100% offline if key is blank. |
| `terms.txt` | Multilingual keyword cues (English, Marathi, Hindi, Hinglish) for all 30 categories (`C001`–`C030`). |
| `index.html`, `ui.js`, `style.css` | **Frontend UI.** 4 tabs: **Report**, **Track**, **Officer desk** (KPIs, Queue, Work Orders, History RAG, Departments), and **Traces**. |
| `local.sqlite` *(auto-created)* | **Built-in SQL database.** Stores master CSV tables, tickets, work orders, audit logs, and simulated messages. No MySQL/MongoDB install needed! |
| `judge.py` | **Read-only trace viewer** (`http://127.0.0.1:8766`). Shows latest 250 AI/Officer actions without secrets or raw complaint text. |
| `trace_export.py` | Sends structured audit logs live to **Langfuse Cloud v4** (OpenTelemetry `/api/public/otel/v1/traces`). |
| `test_app.py` | Automated tests (`6/6` passing) verifying policy safety, access control, feedback loop, grouping, and API extensions. |
| `Start.bat` | Double-click Windows launcher to start the app easily. |
| `.env.example` | Safe template showing where to put your private API keys (never commit `.env`!). |
| `data/` | The 3 synthetic HackFusion CSV datasets (`grievance_category_master.csv`, `department_directory.csv`, `mock_grievance_history.csv`). |
| `PS/` | Official HackFusion 4.0 dataset guide PDF and reference notes. |

---

## How to Run From Scratch (Zero Setup, 2 Minutes)

**No `pip install` needed!** Works with plain **Python 3.10+**.

### Step 1: Check Python is installed
```powershell
py -3 --version
```
*(If Python is not installed, download Python 3.10+ from [python.org](https://www.python.org/downloads/) and tick **"Add python.exe to PATH"**.)*

### Step 2: Clone this repo from GitHub
```powershell
git clone https://github.com/Onkarnagargoje/Nivaran.git
cd Nivaran
```

### Step 3 *(Optional)*: Add Gemini AI & Langfuse keys
If you want AI summaries for unseen complaints and live Langfuse tracing, copy `.env.example` to `.env`:

- **Windows (PowerShell):**
  ```powershell
  Copy-Item .env.example .env
  ```
- **macOS / Linux:**
  ```bash
  cp .env.example .env
  ```
Then open `.env` and fill in your keys (never share or push `.env` to GitHub!):
```env
GEMINI_API_KEY=your_gemini_key_here
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-3.5-flash-lite

LANGFUSE_BASE_URL=https://cloud.langfuse.com
LANGFUSE_PUBLIC_KEY=your_project_id_or_public_key
LANGFUSE_SECRET_KEY=your_secret_key
```
*(If you skip Step 3, the app still runs 100% offline using the local engine!)*

### Step 4: Start the app
- **Windows:** Double-click **`Start.bat`**, or run:
  ```powershell
  py -3 app.py
  ```
- **macOS / Linux:**
  ```bash
  python3 app.py
  ```
- Open **`http://127.0.0.1:8765`** in your browser.
- **Officer desk & Traces PIN:** **`4826`** *(override with `OFFICER_PIN` in `.env`)*.

### Step 5 *(Optional)*: Trace viewers (in separate terminals)
Keep `app.py` running, open a **new terminal** inside `Nivaran`, and run:
- **Local read-only trace viewer** (`http://127.0.0.1:8766`):
  ```powershell
  py -3 judge.py
  ```
- **Live Langfuse Cloud v4 export** (requires Langfuse keys in `.env`):
  ```powershell
  py -3 trace_export.py
  ```

### Step 6: Stop or reset
- Press **`Ctrl + C`** in the terminal to stop the server.
- To start with a fresh empty ticket database before a demo, stop `app.py`, delete `local.sqlite`, and start `app.py` again (it auto-recreates the database from `data/` CSVs).

> **मराठीत वापरण्यासाठी:** **Report** वर **मराठी** भाषा निवडा → तालुक्याचं नाव आणि समस्या लिहा किंवा बोला → **तपशील तपासा** → **तक्रार पाठवा**. दिलेला क्रमांक (`NV-...`) आणि गुप्त कोड जपून ठेवा आणि **Track** वरून स्थिती पहा.

---

## Backend & Database (For Teammates)

- **No separate backend framework needed** — `app.py` is the live REST API server.
- **No separate database install needed** — `local.sqlite` is created automatically on first run. To inspect it visually, install the **SQLite Viewer** extension in VS Code and click `local.sqlite`.

### Main API Routes
*(Officer routes require header `X-Pin: 4826`)*

| Method & Route | Who can call | What it does |
|---|---|---|
| `GET /api/categories` | Public | Lists all 30 categories & policy flags |
| `GET /api/departments` | Public | Lists all 20 departments & mock webhooks |
| `GET /api/grievances/history?q=...&category=...` | Public | Searches 800 synthetic past cases (RAG) |
| `POST /api/draft` | Public | Runs AI intake, returns suggestion, `missing` fields, `llm_summary`, `policy_flags` & past precedents |
| `POST /api/grievances` | Public | Submits a confirmed ticket, returns `id` + private `secret` |
| `POST /api/track` | Citizen (secret) | Shows private ticket status & timeline |
| `POST /api/action` | Citizen / Officer | Confirm/Dispute resolution, or Start/Escalate/Assign/Resolve/Group |
| `PATCH /api/grievances/{id}/assign` | Officer | Reassigns department/assignee with audit log |
| `PATCH /api/grievances/{id}/status` | Officer | Updates status (closing sensitive cases requires `human_confirmed: true`) |
| `GET /api/work-orders` / `POST /api/work-orders` | Officer | Views or creates mock work orders (`WO-...`) |
| `GET /api/stats` | Officer | Live KPI counts for the Officer Desk |
| `GET /api/audit-logs` | Officer | Latest 500 `AI_SYSTEM` / `HUMAN_OFFICER` / `CITIZEN` trace events |

---

## 3 Easy Demo Scenarios (For Judges / Video)

1. **Routine auto-resolved case (`C013`):** Report → click **Certificate** → Review draft → Submit. It registers mock record check `RC-NV-...`. In **Track**, try **Dispute & reopen** or **Confirm resolution**.
2. **Sensitive case kept in human review (`C017` / `C026`):** Report → **मराठी** → **सुरक्षा** → Submit. Open **Officer desk** (`4826`) — it stays in **Human review**, raw text is hidden, and AI never auto-closes it.
3. **Duplicate + SLA alert + Unseen Gemini AI:**
   - Submit the **Potholes** sample 3 times in **Loha** → click **Link incident** (`INC-...`) and check **SLA alerts**.
   - Type an unseen Hinglish complaint like **`Paani yena gely`** → see **Gemini (`gemini-3.5-flash-lite`)** detect **`C004` (Irregular water supply)** with an **AI Summary**.
   - Open **Work orders**, **History RAG**, **Traces**, and your **Langfuse** dashboard to show full traceability.

---

## Run Tests

```powershell
py -3 -m unittest -v
```

Checks dataset integrity, PIN/secret access control, sensitive policy rules, confirm/dispute feedback loop, duplicate grouping, work orders, RAG history search, stats, and `policy_rule` audit logging.

---

## Responsible AI & Safety Rules

- Sensitive or identity-hiding complaints are **never auto-closed** and raw text is discarded (`Withheld • confidential review`).
- No automated rejection or legal liability decisions.
- Priority considers **urgency, severity, and affected population** — not just complaint count.
- `.env` and `*.sqlite*` are gitignored so private API keys and local data are never pushed to GitHub.
