"""Central config: project paths + secrets read ONLY from env vars / Streamlit secrets."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
MODELS_DIR = ROOT / "models"

try:  # local development convenience only; .env is git-ignored
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:
    pass


def get_secret(name: str, default=None):
    """Env var first, then st.secrets (Streamlit Cloud). Never hardcode keys."""
    value = os.getenv(name)
    if value:
        return value
    try:
        import streamlit as st

        if name in st.secrets:
            return st.secrets[name]
    except Exception:  # no secrets file / not running under streamlit
        pass
    return default
