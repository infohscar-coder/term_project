from streamlit.testing.v1 import AppTest

from pathlib import Path
APP = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")


def test_default_is_light():
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert at.session_state["dark"] is False
