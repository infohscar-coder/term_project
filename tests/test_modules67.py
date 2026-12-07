import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from core import automl, benchmark, recommender

client = TestClient(app)
LIKED = [{"title": "Toy Story (1995)", "rating": 5}, {"title": "Aladdin (1992)", "rating": 5}]


# ---------------- recommender
def test_recommend_makes_sense_and_excludes_seen():
    res = recommender.recommend(LIKED, 8)
    titles = [r["title"] for r in res["recommendations"]]
    assert res["recommendations"] and "Toy Story (1995)" not in titles and "Aladdin (1992)" not in titles
    assert any(t in titles for t in ["Toy Story 2 (1999)", "Beauty and the Beast (1991)", "Lion King, The (1994)"])
    assert res["recommendations"][0]["match"] == 100.0


def test_recommend_filters_and_errors():
    res = recommender.recommend(LIKED, 10, genres=["Comedy"], year_from=1995)
    assert all("Comedy" in r["genres"] and r["year"] >= 1995 for r in res["recommendations"])
    with pytest.raises(ValueError, match="Unknown movie"):
        recommender.recommend([{"title": "No Such Film (2020)", "rating": 5}])
    with pytest.raises(ValueError, match="neutral"):
        recommender.recommend([{"title": "Toy Story (1995)", "rating": 3}])
    with pytest.raises(ValueError):
        recommender.recommend([])


def test_recommender_beats_popularity_baseline():
    ev = recommender.evaluate(200, 10)
    assert ev["hit_rate"] > ev["popularity_baseline_hit_rate"]


def test_recommender_api():
    assert len(client.get("/api/recommender/catalog").json()["movies"]) > 1000
    ok = client.post("/api/recommender/recommend", json={"liked": LIKED, "n": 5})
    assert ok.status_code == 200 and len(ok.json()["recommendations"]) == 5
    assert client.post("/api/recommender/recommend", json={"liked": []}).status_code == 422
    assert client.post("/api/recommender/recommend", json={"liked": [{"title": "Toy Story (1995)", "rating": 9}]}).status_code == 422
    assert client.post("/api/recommender/recommend", json={"liked": [{"title": "Nope (1999)", "rating": 5}]}).status_code == 422
    assert client.get("/api/recommender/evaluate?n_users=10").status_code == 422


# ---------------- automl
def test_automl_classification_regression_multiclass():
    df = benchmark.load_titanic()
    c = automl.run_automl(df, "Survived")
    assert c["task"] == "classification" and c["best_model"] and c["leaderboard"][0]["F1"] > 0.6
    assert c["importance"][0]["feature"] == "Sex"
    assert {d["column"] for d in c["dropped_columns"]} >= {"Name", "Ticket", "PassengerId"}
    r = automl.run_automl(df, "Fare")
    assert r["task"] == "regression" and "R2" in r["leaderboard"][0]
    m = automl.run_automl(df, "Pclass")
    assert m["task"] == "classification" and m["classes"] == ["1", "2", "3"]


def test_automl_validation():
    df = benchmark.load_titanic()
    with pytest.raises(ValueError, match="not found"):
        automl.run_automl(df, "Nope")
    with pytest.raises(ValueError, match="at least"):
        automl.run_automl(df.head(10), "Survived")
    with pytest.raises(ValueError):
        automl.run_automl(df, "Survived", test_size=0.9)
    with pytest.raises(ValueError, match="empty"):
        automl.read_csv(b"")
    with pytest.raises(ValueError, match="two columns"):
        automl.read_csv(b"a\n1\n2\n")


def test_automl_api_roundtrip_with_custom_csv():
    rng = pd.Series(range(200))
    csv = pd.DataFrame({"x1": rng % 7, "x2": (rng * 3) % 11, "city": ["a", "b", "c", "d"] * 50, "label": (rng % 7 > 3).map({True: "yes", False: "no"})})
    data = csv.to_csv(index=False).encode()
    f = {"file": ("mine.csv", io.BytesIO(data), "text/csv")}
    prof = client.post("/api/automl/profile", files=f).json()
    assert prof["rows"] == 200 and prof["columns"] == 4
    f = {"file": ("mine.csv", io.BytesIO(data), "text/csv")}
    res = client.post("/api/automl/run", files=f, data={"target": "label", "test_size": "0.25", "seed": "1"})
    assert res.status_code == 200 and res.json()["leaderboard"][0]["Accuracy"] > 0.9
    f = {"file": ("mine.csv", io.BytesIO(data), "text/csv")}
    assert client.post("/api/automl/run", files=f, data={"target": "zzz"}).status_code == 422
