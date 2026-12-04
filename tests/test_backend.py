import os, tempfile
os.environ["STATE_PATH"] = os.path.join(tempfile.mkdtemp(), "state.json")
os.environ.pop("GEMINI_API_KEY", None)

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from core import autoreply, benchmark, rag

client = TestClient(app)
GOOD = {"comment_id": "c1", "post_id": "p1", "author": "kim", "content": "Is shipping free?"}


@pytest.fixture(autouse=True)
def _reset():
    autoreply.STORE.reset()
    yield


def test_health_and_root():
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/").status_code == 200


def test_webhook_completes_and_stores():
    r = client.post("/webhook/comment", json=GOOD)
    assert r.status_code == 200 and r.json()["duplicate"] is False
    rec = client.get("/comments/c1").json()
    assert rec["status"] == "completed" and rec["ai_reply"] and rec["reply_source"] == "template"


@pytest.mark.parametrize("bad", [
    {}, {**GOOD, "content": ""}, {**GOOD, "author": "   "},
    {k: v for k, v in GOOD.items() if k != "post_id"}, {**GOOD, "content": "x" * 2001},
])
def test_webhook_rejects_invalid(bad):
    assert client.post("/webhook/comment", json=bad).status_code == 422
    assert client.get("/comments").json() == []


def test_duplicate_comment_id_not_reprocessed():
    client.post("/webhook/comment", json=GOOD)
    first = client.get("/comments/c1").json()
    r = client.post("/webhook/comment", json={**GOOD, "content": "different text"})
    assert r.json()["duplicate"] is True
    assert client.get("/comments/c1").json()["content"] == first["content"]
    assert len(client.get("/comments").json()) == 1


def test_failure_is_tracked_and_retry(monkeypatch):
    def boom(*a, **k): raise RuntimeError("llm down")
    monkeypatch.setattr(autoreply, "build_reply", boom)
    client.post("/webhook/comment", json=GOOD)
    assert client.get("/comments/c1").json()["status"] == "failed"
    assert "llm down" in client.get("/errors").json()[0]["error"]
    monkeypatch.undo()
    assert client.post("/comments/c1/retry").json()["status"] == "completed"
    assert client.post("/comments/c1/retry").status_code == 409
    assert client.post("/comments/nope/retry").status_code == 404


def test_settings_and_disabled():
    assert client.put("/settings", json={"auto_reply_enabled": False, "tone": "concise"}).status_code == 200
    client.post("/webhook/comment", json=GOOD)
    rec = client.get("/comments/c1").json()
    assert rec["status"] == "completed" and rec["ai_reply"] is None and rec["reply_source"] == "disabled"
    assert client.put("/settings", json={"tone": "angry"}).status_code == 422
    assert client.get("/comments?status=bogus").status_code == 400


DOC = (b"Acme Corp was founded in 2015 in Seoul.\n\nThe refund policy allows returns within 30 days "
       b"of purchase with a receipt.\n\nSupport hours are 9am to 6pm on weekdays.")


def test_rag_found_and_missing():
    r = client.post("/api/rag", files={"file": ("d.txt", DOC)}, data={"question": "How many days do I have for returns?"})
    assert r.status_code == 200 and r.json()["grounded"] and "30 days" in r.json()["answer"]
    r = client.post("/api/rag", files={"file": ("d.txt", DOC)}, data={"question": "Who is the CEO's favorite quantum chromodynamics theorist?"})
    assert r.json()["grounded"] is False and r.json()["answer"] == rag.NOT_FOUND


def test_rag_bad_input():
    assert client.post("/api/rag", files={"file": ("d.txt", b"")}, data={"question": "x"}).status_code == 400
    assert client.post("/api/rag", files={"file": ("d.txt", DOC)}, data={"question": "  "}).status_code == 400


def test_vision_missing_deps_is_clean_error():
    from PIL import Image; import io
    buf = io.BytesIO(); Image.new("RGB", (8, 8)).save(buf, "PNG")
    for ep in ("/api/classify", "/api/yolo"):
        r = client.post(ep, files={"file": ("a.png", buf.getvalue())})
        assert r.status_code in (200, 503)
        if r.status_code == 503:
            assert r.json()["detail"]
    assert client.post("/api/classify", files={"file": ("a.png", b"")}).status_code == 400
    assert client.post("/api/classify", files={"file": ("a.png", b"notimage")}).status_code in (503,)


def test_titanic_benchmark_six_models():
    res = client.get("/api/titanic/benchmark")
    assert res.status_code == 200
    d = res.json()
    assert len(d) == 6 and all(set(v) == set(benchmark.METRICS) for v in d.values())
    assert all(0 <= x <= 1 for v in d.values() for x in v.values())


def test_second_dataset_eda():
    d = client.get("/api/movielens/eda").json()
    assert d["sizes"]["ratings"] > 900_000 and len(d["mean_by_age"]) == 7
