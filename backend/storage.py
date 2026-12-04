"""Backward-compatible storage API; the real implementation lives in core.autoreply (shared with Streamlit)."""
from core.autoreply import STORE, CommentStore  # noqa: F401


def save_comment(record: dict) -> dict:
    STORE.add_if_absent(record)
    return record


def get_all_comments() -> list:
    return STORE.all()
