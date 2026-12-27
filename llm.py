"""Optional OpenAI-compatible LLM helper (xAI Grok / Groq) using Python stdlib only.

Safety contract:
- Reads GROK_API_KEY from environment or local .env (never hardcoded).
- Falls back cleanly to None whenever key is missing, placeholder, or API errors.
- Returns advisory structured suggestions ONLY; Category Master policy flags
  and human-review gates in app.py / engine.py always remain the source of truth.
"""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

PLACEHOLDERS = {
    "",
    "your_grok_api_key_here",
    "your_groq_api_key_here",
    "REPLACE_ME",
    "CHANGE_ME",
}


def load_dotenv(path=".env"):
    """Load simple KEY=VALUE lines from .env without overriding existing env vars."""
    p = Path(path)
    if not p.is_file():
        return
    for raw in p.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


load_dotenv()


def _key():
    return (os.getenv("GEMINI_API_KEY", "") or os.getenv("GROK_API_KEY", "")).strip()


def _base_url():
    if os.getenv("GEMINI_API_KEY", "").strip():
        return os.getenv(
            "LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai"
        ).strip().rstrip("/")
    return (
        os.getenv("LLM_BASE_URL") or os.getenv("GROK_BASE_URL", "https://api.x.ai/v1")
    ).strip().rstrip("/")


def model_name():
    if os.getenv("GEMINI_API_KEY", "").strip():
        return os.getenv("LLM_MODEL", "gemini-3.5-flash-lite").strip()
    return (os.getenv("LLM_MODEL") or os.getenv("GROK_MODEL", "grok-3-mini")).strip()


def configured():
    k = _key()
    return bool(k and k not in PLACEHOLDERS and len(k) >= 12)


def classify(text, cats, towns, timeout=10):
    """Ask Grok/Groq for advisory JSON classification.

    Returns dict with keys: category_id, town, confidence, summary, urgent, many
    or None if disabled / unavailable / invalid response.
    """
    if not configured():
        return None

    cat_list = "\n".join(
        f"- {cid}: {c['category']} / {c['subcategory']} (sensitive={c['sensitive']})"
        for cid, c in cats.items()
    )
    town_list = ", ".join(towns)
    prompt = (
        "You are a grievance intake assistant for Nanded district (English, Marathi, Hindi). "
        "Classify the citizen complaint into the single closest category_id and taluka.\n"
        "Respond with ONLY a valid JSON object (no markdown fences) with keys:\n"
        '{"category_id":"C001","town":"Loha or empty string","confidence":0-100,'
        '"summary":"1 short neutral sentence","urgent":true/false,"many":true/false}\n\n'
        f"Valid category_id values:\n{cat_list}\n\n"
        f"Valid talukas: {town_list}\n\n"
        f"Complaint: {text[:1200]}"
    )
    body = json.dumps(
        {
            "model": model_name(),
            "temperature": 0.1,
            "messages": [
                {
                    "role": "system",
                    "content": "Output strict JSON only. Never invent category IDs or talukas.",
                },
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        _base_url() + "/chat/completions",
        data=body,
        headers={
            "Authorization": f"Bearer {_key()}",
            "Content-Type": "application/json",
            "User-Agent": "Nivaran-HackFusion/1.0",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            data = json.load(res)
        content = data["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.strip("`").removeprefix("json").strip()
        parsed = json.loads(content)
        cid = str(parsed.get("category_id", "")).strip()
        if cid not in cats:
            return None
        town = str(parsed.get("town", "")).strip()
        if town not in towns:
            town = ""
        conf = int(parsed.get("confidence", 0))
        conf = max(0, min(100, conf))
        return dict(
            category_id=cid,
            town=town,
            confidence=conf,
            summary=str(parsed.get("summary", "")).strip()[:240],
            urgent=bool(parsed.get("urgent", False)),
            many=bool(parsed.get("many", False)),
            model=model_name(),
        )
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError):
        return None
