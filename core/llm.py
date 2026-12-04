"""Thin Gemini wrapper. Key comes from GEMINI_API_KEY (env / Streamlit secrets)."""
from core.config import get_secret


class LLMUnavailable(RuntimeError):
    """No key configured or SDK missing (not an API failure)."""


def llm_configured() -> bool:
    return bool(get_secret("GEMINI_API_KEY") or get_secret("GOOGLE_API_KEY"))


def generate_text(prompt: str, timeout_s: int = 20) -> str:
    key = get_secret("GEMINI_API_KEY") or get_secret("GOOGLE_API_KEY")
    if not key:
        raise LLMUnavailable("GEMINI_API_KEY is not set.")
    try:
        from google import genai
    except ImportError as e:
        raise LLMUnavailable("The 'google-genai' package is not installed.") from e
    client = genai.Client(api_key=key, http_options={"timeout": timeout_s * 1000})
    model = get_secret("GEMINI_MODEL", "gemini-3.5-flash-lite")
    resp = client.models.generate_content(model=model, contents=prompt)
    text = (getattr(resp, "text", None) or "").strip()
    if not text:
        raise RuntimeError("Gemini returned an empty response.")
    return text
