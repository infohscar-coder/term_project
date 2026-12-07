import os, tempfile
os.environ["STATE_PATH"] = os.path.join(tempfile.mkdtemp(), "state.json")
os.environ.pop("BACKEND_URL", None)
os.environ.pop("GEMINI_API_KEY", None)
from streamlit.testing.v1 import AppTest

APP = os.path.join(os.path.dirname(__file__), "..", "frontend", "app.py")


def run(module):
    at = AppTest.from_file(APP, default_timeout=180).run()
    at.sidebar.radio[0].set_value(module).run()
    return at


def test_every_page_loads_without_exception():
    for m in [s for s in AppTest.from_file(APP).run().sidebar.radio[0].options]:
        at = run(m)
        assert not at.exception, (m, at.exception)


def test_autoreply_local_flow_and_duplicate():
    at = run("1. Gemini Auto-Reply Webhook")
    ti = {t.label: t for t in at.text_input}
    ti["comment_id"].set_value("dup-1"); ti["author"].set_value("lee")
    at.text_area[0].set_value("When will my order ship?")
    at.button[1].click().run()
    assert not at.exception and any("Accepted" in s.value for s in at.success)
    at.button[1].click().run()
    assert any("already received" in i.value for i in at.info)


def test_autoreply_rejects_empty_content():
    at = run("1. Gemini Auto-Reply Webhook")
    at.text_input[2].set_value("lee")
    at.button[1].click().run()
    assert any("content" in e.value for e in at.error)


def test_benchmark_page_options():
    at = run("2. Titanic ML Benchmark & EDA")
    # nothing runs until the user asks
    assert not any("completed" in s.value for s in at.success)
    at.multiselect[0].set_value(["KNN", "XGBoost"])
    [b for b in at.button if b.label.startswith("Run Benchmark")][0].click().run()
    assert not at.exception and any("completed" in s.value for s in at.success)


def test_titanic_predictor_and_eda_filters():
    at = run("2. Titanic ML Benchmark & EDA")
    [b for b in at.get("form_submit_button") if b.proto.label == "Get my boarding pass"][0].click().run()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert "Passengers like you" in metrics and "Overall survival rate" in metrics
    assert at.session_state["pass"]["res"]["survival_probability"] >= 0
    assert any(b.label == "Run all models" for b in at.button)
    assert metrics["Passengers"] == "891"


def test_overview_open_button_navigates():
    at = AppTest.from_file(APP, default_timeout=180).run()
    at.button(key="open4").click().run()
    assert at.sidebar.radio[0].value == "5. RAG Document Q&A" and not at.exception


def test_vision_pages_degrade_gracefully():
    at = run("3. ResNet-18 Image Classification")
    assert not at.exception


def test_rag_chat_history():
    at = run("5. RAG Document Q&A")
    assert not at.exception


def test_module6_and_7_pages_are_idle_until_used():
    at = run("6. Movie Recommender")
    assert not at.exception and not at.get("progress")
    at = run("7. CSV AutoML Lab")
    assert not at.exception and any("Upload a CSV" in i.value for i in at.info)


def test_automl_page_with_titanic_sample():
    at = run("7. CSV AutoML Lab")
    [b for b in at.button if "Titanic CSV" in b.label][0].click().run()
    assert not at.exception
    [b for b in at.button if b.label == "Train and compare models"][0].click().run()
    assert not at.exception and any("scored best" in s.value for s in at.success)


def test_recommender_page_flow():
    at = run("6. Movie Recommender")
    [b for b in at.button if b.label == "Start the recommender"][0].click().run()
    assert not at.exception
    at.multiselect[0].set_value(["Toy Story (1995)", "Aladdin (1992)"]).run()
    [b for b in at.button if b.label == "Recommend"][0].click().run()
    assert not at.exception and any("recommendations from" in s.value for s in at.success)


def test_logo_button_returns_to_overview():
    at = run("2. Titanic ML Benchmark & EDA")
    assert at.sidebar.radio[0].value == "2. Titanic ML Benchmark & EDA"
    at.button(key="brand_btn").click().run()
    assert not at.exception and at.sidebar.radio[0].value == "Overview"


def test_style_and_explanation_switches():
    from streamlit.testing.v1 import AppTest
    from pathlib import Path
    app = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")
    at = AppTest.from_file(app, default_timeout=60).run()
    assert not at.exception
    assert at.session_state["explain"] is True
    for style in ("Diagonal", "Aurora", "Classic"):
        at.selectbox(key="style").set_value(style).run()
        assert not at.exception, style
    at.toggle(key="explain").set_value(False).run()
    at.toggle(key="dark").set_value(True).run()
    assert not at.exception


def _page(nav):
    from streamlit.testing.v1 import AppTest
    from pathlib import Path
    app = str(Path(__file__).resolve().parents[1] / "frontend" / "app.py")
    at = AppTest.from_file(app, default_timeout=90)
    at.session_state["nav"] = nav
    return at.run()


def _click(at, label):
    next(b for b in at.button if b.label == label).click()
    return at.run()


def test_saved_demo_results_benchmark():
    at = _page("2. Titanic ML Benchmark & EDA")
    at = _click(at, "Load saved demo results")
    assert not at.exception
    assert any("Best Recall" in m.label for m in at.metric)
    assert any("saved demo results" in c.value for c in at.caption)


def test_saved_demo_results_automl_and_recommender():
    at = _page("7. CSV AutoML Lab")
    at = _click(at, "Load saved demo results")
    assert not at.exception
    assert any(m.label == "Best model" for m in at.metric)
    at = _page("6. Movie Recommender")
    assert not at.exception
