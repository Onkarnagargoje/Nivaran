"""Production-grade Auth, RBAC, signed sessions & rate limiting (Python stdlib only).

Roles (ascending privilege):
- duty_officer: view/handle queue, tasks, evidence, work orders, resolve cases
- supervisor: duty_officer + view hotspots, export reports, send silent reminders
- senior_officer: supervisor + force-resolve loop-blocked/escalated cases
- admin: senior_officer + apply live policy/schema updates, manage users, simulated clock

Demo compatibility:
- Legacy X-Pin header matching OFFICER_PIN is still accepted as 'admin' for automated
  tests and quick hackathon demos (disable in strict prod by setting DISABLE_LEGACY_PIN=1).
- Default demo accounts are seeded into SQLite on first run using salted PBKDF2-HMAC-SHA256.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict, deque

ROLE_ORDER = {
    "duty_officer": 1,
    "supervisor": 2,
    "senior_officer": 3,
    "admin": 4,
}

# Salted PBKDF2-HMAC-SHA256 parameters
PBKDF2_ITERS = 120_000
SESSION_TTL_SECONDS = int(os.getenv("SESSION_TTL_SECONDS", str(8 * 3600)))

_SECRET_CACHE = None


def _session_secret():
    global _SECRET_CACHE
    env_sec = os.getenv("SESSION_SECRET", "").strip()
    if env_sec:
        return env_sec.encode("utf-8")
    if _SECRET_CACHE is None:
        # Per-process random key (set SESSION_SECRET in prod for persistence across restarts)
        _SECRET_CACHE = secrets.token_bytes(32)
    return _SECRET_CACHE


def hash_password(password, salt_hex=None):
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERS)
    return f"pbkdf2_sha256${PBKDF2_ITERS}${salt.hex()}${dk.hex()}"


def verify_password(password, stored):
    try:
        alg, iters, salt_hex, expected_hex = stored.split("$", 3)
        if alg != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iters),
        )
        return hmac.compare_digest(dk.hex(), expected_hex)
    except (ValueError, TypeError):
        return False


def hash_tracking_secret(secret):
    return hashlib.sha256(("nivaran-track-v1:" + str(secret)).encode("utf-8")).hexdigest()


def issue_token(username, role, full_name="", dept_id=""):
    payload = {
        "sub": username,
        "role": role,
        "name": full_name or username,
        "dept": dept_id,
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_session_secret(), raw, hashlib.sha256).digest()
    return raw.decode("ascii") + "." + base64.urlsafe_b64encode(sig).decode("ascii")


def verify_token(token):
    if not token or "." not in token:
        return None
    try:
        raw_s, sig_s = token.split(".", 1)
        raw = raw_s.encode("ascii")
        expected = hmac.new(_session_secret(), raw, hashlib.sha256).digest()
        actual = base64.urlsafe_b64decode(sig_s.encode("ascii"))
        if not hmac.compare_digest(expected, actual):
            return None
        payload = json.loads(base64.urlsafe_b64decode(raw).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if payload.get("role") not in ROLE_ORDER:
            return None
        return payload
    except Exception:
        return None


def has_role(user, min_role):
    if not user:
        return False
    return ROLE_ORDER.get(user.get("role", ""), 0) >= ROLE_ORDER.get(min_role, 99)


def init_users_table(db):
    db.execute(
        """CREATE TABLE IF NOT EXISTS users(
            username TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            full_name TEXT NOT NULL,
            department_id TEXT DEFAULT '',
            active INTEGER DEFAULT 1,
            created_at TEXT
        )"""
    )
    count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if count == 0:
        demo_pass = os.getenv("DEMO_OFFICER_PASS", "Nivaran@2026")
        admin_pass = os.getenv("ADMIN_PASSWORD", "Admin@2026")
        seed = [
            ("officer", hash_password(demo_pass), "duty_officer", "Duty Officer (Nanded)", "D001"),
            ("supervisor", hash_password(demo_pass), "supervisor", "District Supervisor", "D002"),
            ("senior", hash_password(demo_pass), "senior_officer", "Senior Redressal Officer", "D001"),
            ("admin", hash_password(admin_pass), "admin", "District Collector Admin", ""),
        ]
        db.executemany(
            "INSERT INTO users(username,password_hash,role,full_name,department_id,active,created_at) VALUES(?,?,?,?,?,1,datetime('now'))",
            seed,
        )


class RateLimiter:
    """In-memory per-IP sliding window rate limiter."""

    def __init__(self, max_requests=120, window_seconds=60):
        self.max_requests = max_requests
        self.window = window_seconds
        self._hits = defaultdict(deque)

    def allow(self, key):
        now_ts = time.time()
        q = self._hits[key]
        while q and now_ts - q[0] > self.window:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(now_ts)
        return True
