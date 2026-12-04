"""Auto-reply / webhook engine: validation, dedupe by comment_id, status tracking, settings, errors."""
import json
import threading
import time
from typing import Optional

from core.config import DATA_DIR, get_secret
from core.llm import LLMUnavailable, generate_text

STATUSES = ("pending", "processing", "completed", "failed")
REQUIRED_FIELDS = ("comment_id", "post_id", "author", "content")
MAX_CONTENT = 2000
DEFAULT_SETTINGS = {
    "auto_reply_enabled": True,
    "tone": "friendly",  # friendly | professional | concise
    "language": "auto",  # auto | English | Korean
    "max_chars": 500,
    "signature": "",
}
TONES = ("friendly", "professional", "concise")
LANGUAGES = ("auto", "English", "Korean")


def validate_payload(payload) -> dict:
    """Return a cleaned payload or raise ValueError listing every problem."""
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a JSON object.")
    problems, clean = [], {}
    for f in REQUIRED_FIELDS:
        v = payload.get(f)
        if v is None or not isinstance(v, (str, int)) or not str(v).strip():
            problems.append(f"'{f}' is required and must be a non-empty string")
        else:
            clean[f] = str(v).strip()
    if "content" in clean and len(clean["content"]) > MAX_CONTENT:
        problems.append(f"'content' must be at most {MAX_CONTENT} characters")
    if problems:
        raise ValueError("; ".join(problems))
    return clean


class CommentStore:
    """Thread-safe store, optionally persisted to a JSON file (best effort)."""

    def __init__(self, path=None):
        self._lock = threading.RLock()
        self.path = path
        self.records: dict = {}
        self.errors: list = []
        self.settings: dict = dict(DEFAULT_SETTINGS)
        self._load()

    def _load(self):
        if not self.path:
            return
        try:
            data = json.loads(open(self.path, encoding="utf-8").read())
            self.records = data.get("records", {})
            self.errors = data.get("errors", [])
            self.settings = {**DEFAULT_SETTINGS, **data.get("settings", {})}
            for r in self.records.values():  # crashed mid-flight -> not stuck forever
                if r.get("status") in ("pending", "processing"):
                    r["status"], r["error"] = "failed", "Interrupted by restart"
        except (OSError, ValueError):
            pass

    def _save(self):
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = str(self.path) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"records": self.records, "errors": self.errors, "settings": self.settings},
                          fh, ensure_ascii=False)
            import os
            os.replace(tmp, self.path)
        except OSError:
            pass  # read-only filesystem etc. -> in-memory only

    def add_if_absent(self, rec: dict) -> bool:
        with self._lock:
            if rec["comment_id"] in self.records:
                return False
            self.records[rec["comment_id"]] = rec
            self._save()
            return True

    def get(self, cid: str) -> Optional[dict]:
        with self._lock:
            r = self.records.get(cid)
            return dict(r) if r else None

    def update(self, cid: str, **kw):
        with self._lock:
            self.records[cid].update(kw, updated_at=time.time())
            self._save()

    def all(self) -> list:
        with self._lock:
            return sorted((dict(r) for r in self.records.values()), key=lambda r: r["created_at"], reverse=True)

    def log_error(self, cid, message):
        with self._lock:
            self.errors.append({"time": time.strftime("%Y-%m-%d %H:%M:%S"), "comment_id": cid, "error": message})
            self.errors = self.errors[-200:]
            self._save()

    def set_settings(self, new: dict) -> dict:
        s = {**self.settings}
        for k in DEFAULT_SETTINGS:
            if k in new and new[k] is not None:
                s[k] = new[k]
        if s["tone"] not in TONES:
            raise ValueError(f"tone must be one of {TONES}")
        if s["language"] not in LANGUAGES:
            raise ValueError(f"language must be one of {LANGUAGES}")
        s["max_chars"] = int(s["max_chars"])
        if not 50 <= s["max_chars"] <= 2000:
            raise ValueError("max_chars must be between 50 and 2000")
        s["auto_reply_enabled"] = bool(s["auto_reply_enabled"])
        s["signature"] = str(s["signature"])[:200]
        with self._lock:
            self.settings = s
            self._save()
            return dict(s)

    def reset(self):
        with self._lock:
            self.records, self.errors, self.settings = {}, [], dict(DEFAULT_SETTINGS)
            self._save()


_state_path = get_secret("STATE_PATH")
STORE = CommentStore(path=__import__("pathlib").Path(_state_path) if _state_path else DATA_DIR / "state.json")


def build_reply(content: str, author: str, settings: dict):
    """Return (reply_text, source). Uses Gemini when configured, else a clearly labelled template."""
    lang = "the same language as the comment" if settings["language"] == "auto" else settings["language"]
    prompt = (
        f"You are a customer-support assistant. Write a {settings['tone']} reply to this comment from "
        f"'{author}'. Reply in {lang}. At most {settings['max_chars']} characters. "
        f"Do not invent facts, prices or policies. Output only the reply text.\n\nComment:\n{content}"
    )
    try:
        text = generate_text(prompt)
        source = "gemini"
    except LLMUnavailable:
        text = f"Hi {author}, thank you for your comment! We've received it and will get back to you soon."
        source = "template"
    text = text[: settings["max_chars"]].rstrip()
    if settings.get("signature"):
        text = f"{text}\n{settings['signature']}"
    return text, source


def submit_comment(payload, store: CommentStore = STORE):
    """Validate + register as 'pending'. Returns (record, created). Duplicate comment_id -> (existing, False)."""
    clean = validate_payload(payload)
    now = time.time()
    rec = {**clean, "status": "pending", "ai_reply": None, "reply_source": None, "error": None,
           "created_at": now, "updated_at": now}
    created = store.add_if_absent(rec)
    return store.get(clean["comment_id"]), created


def run_processing(cid: str, store: CommentStore = STORE):
    """pending|failed -> processing -> completed|failed. Never raises."""
    rec = store.get(cid)
    if not rec or rec["status"] not in ("pending", "failed"):
        return
    store.update(cid, status="processing", error=None)
    try:
        settings = dict(store.settings)
        if not settings["auto_reply_enabled"]:
            store.update(cid, status="completed", ai_reply=None, reply_source="disabled")
            return
        reply, source = build_reply(rec["content"], rec["author"], settings)
        store.update(cid, status="completed", ai_reply=reply, reply_source=source)
    except Exception as e:  # noqa: BLE001 - surface any failure in the record + error log
        msg = f"{type(e).__name__}: {e}"
        store.update(cid, status="failed", error=msg)
        store.log_error(cid, msg)


def process_comment(payload, store: CommentStore = STORE):
    """Synchronous convenience (used by the Streamlit local engine)."""
    rec, created = submit_comment(payload, store)
    if created:
        run_processing(rec["comment_id"], store)
    return store.get(rec["comment_id"]), created


def retry_comment(cid: str, store: CommentStore = STORE):
    rec = store.get(cid)
    if not rec:
        raise KeyError(cid)
    if rec["status"] != "failed":
        raise ValueError(f"Only failed comments can be retried (current status: {rec['status']}).")
    run_processing(cid, store)
    return store.get(cid)
