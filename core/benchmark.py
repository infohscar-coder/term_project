"""Titanic 6-model benchmark + EDA, and MovieLens (2nd pydata-book dataset) EDA. Relative paths only."""
from functools import lru_cache

import numpy as np
import pandas as pd
import requests

from core.config import DATA_DIR

BASE = "https://raw.githubusercontent.com/wesm/pydata-book/3rd-edition/datasets"
TITANIC = ("titanic/train.csv", DATA_DIR / "titanic" / "train.csv")
MOVIELENS = {n: (f"movielens/{n}.dat", DATA_DIR / "movielens" / f"{n}.dat") for n in ("users", "movies", "ratings")}
METRICS = ["Recall", "F1-Score", "AUROC", "PRAUC"]
AGE_GROUPS = {1: "<18", 18: "18-24", 25: "25-34", 35: "35-44", 45: "45-49", 50: "50-55", 56: "56+"}


class DatasetUnavailable(RuntimeError):
    pass


def _ensure(remote_rel: str, dest):
    """Use the local copy under data/, else download from wesm/pydata-book (3rd-edition) once."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    try:
        r = requests.get(f"{BASE}/{remote_rel}", timeout=(5, 60))
        r.raise_for_status()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(r.content)
        return dest
    except requests.RequestException as e:
        raise DatasetUnavailable(
            f"Could not load '{remote_rel}'. Put the file at '{dest}' or check your internet connection ({e})."
        ) from e


def load_titanic() -> pd.DataFrame:
    return pd.read_csv(_ensure(*TITANIC))


# ---------------------------------------------------------------- Titanic benchmark
def _models():
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.naive_bayes import GaussianNB
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.tree import DecisionTreeClassifier
    from xgboost import XGBClassifier

    return {
        "KNN": KNeighborsClassifier(),
        "Logistic Regression": LogisticRegression(max_iter=1000),
        "Naive Bayes": GaussianNB(),
        "Decision Tree": DecisionTreeClassifier(random_state=42),
        "Random Forest": RandomForestClassifier(random_state=42),
        "XGBoost": XGBClassifier(eval_metric="logloss", random_state=42, n_jobs=1),
    }


@lru_cache(maxsize=1)
def run_titanic_benchmark() -> dict:
    """{model: {Recall, F1-Score, AUROC, PRAUC}}. Imputer/scaler are fit on the train split only (no leakage)."""
    from sklearn.impute import SimpleImputer
    from sklearn.metrics import auc, f1_score, precision_recall_curve, recall_score, roc_auc_score
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    df = load_titanic()
    X = df[["Pclass", "Sex", "Age", "SibSp", "Parch", "Fare", "Embarked"]].copy()
    X["Sex"] = X["Sex"].map({"male": 0, "female": 1})
    X = pd.get_dummies(X, columns=["Embarked"], drop_first=True, dtype=float)
    y = df["Survived"]
    X_tr, X_va, y_tr, y_va = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)

    out = {}
    for name, model in _models().items():
        pipe = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), model)
        pipe.fit(X_tr, y_tr)
        pred, prob = pipe.predict(X_va), pipe.predict_proba(X_va)[:, 1]
        prec, rec, _ = precision_recall_curve(y_va, prob)
        out[name] = {
            "Recall": round(float(recall_score(y_va, pred)), 4),
            "F1-Score": round(float(f1_score(y_va, pred)), 4),
            "AUROC": round(float(roc_auc_score(y_va, prob)), 4),
            "PRAUC": round(float(auc(rec, prec)), 4),
        }
    return out


@lru_cache(maxsize=1)
def titanic_eda() -> dict:
    df = load_titanic()
    surv = lambda col: (df.groupby(col)["Survived"].agg(["mean", "count"]).reset_index()
                        .rename(columns={"mean": "survival_rate", "count": "n"}).round(4).to_dict("records"))
    return {
        "shape": list(df.shape),
        "survival_rate": round(float(df["Survived"].mean()), 4),
        "missing": {k: int(v) for k, v in df.isna().sum().items() if v > 0},
        "by_sex": surv("Sex"),
        "by_class": surv("Pclass"),
        "age_describe": {k: round(float(v), 2) for k, v in df["Age"].describe().items()},
        "head": df.head(5).fillna("").astype(str).to_dict("records"),
    }


# ---------------------------------------------------------------- 2nd dataset: MovieLens 1M
@lru_cache(maxsize=1)
def movielens_eda() -> dict:
    p = {n: _ensure(*v) for n, v in MOVIELENS.items()}
    users = pd.read_csv(p["users"], sep="::", engine="python", header=None, encoding="latin-1",
                        names=["user_id", "gender", "age", "occupation", "zip"])
    movies = pd.read_csv(p["movies"], sep="::", engine="python", header=None, encoding="latin-1",
                         names=["movie_id", "title", "genres"])
    # '::' separator on 1M rows is very slow with the python engine -> split on ':' with the C engine
    ratings = pd.read_csv(p["ratings"], sep=":", header=None, usecols=[0, 2, 4, 6], encoding="latin-1",
                          names=["user_id", "movie_id", "rating", "timestamp"])
    data = ratings.merge(users, on="user_id").merge(movies, on="movie_id")
    data["age_group"] = data["age"].map(AGE_GROUPS)

    g = lambda col: (data.groupby(col)["rating"].agg(mean_rating="mean", n="count").reset_index().round(4))
    genre = (data.assign(genre=data["genres"].str.split("|")).explode("genre")
             .groupby("genre")["rating"].agg(mean_rating="mean", n="count").reset_index()
             .sort_values("n", ascending=False).head(12).round(4))
    per_movie = data.groupby("title")["rating"].agg(mean_rating="mean", n="count")
    top = per_movie[per_movie["n"] >= 250].sort_values("mean_rating", ascending=False).head(10).reset_index().round(4)
    order = list(AGE_GROUPS.values())
    by_age = g("age_group").set_index("age_group").loc[order].reset_index()
    return {
        "source": "wesm/pydata-book @ 3rd-edition/datasets/movielens",
        "sizes": {"users": len(users), "movies": len(movies), "ratings": len(ratings)},
        "rating_dist": data["rating"].value_counts().sort_index().rename_axis("rating").reset_index(name="count").to_dict("records"),
        "mean_by_gender": g("gender").to_dict("records"),
        "mean_by_age": by_age.to_dict("records"),
        "top_genres": genre.to_dict("records"),
        "top_movies": top.to_dict("records"),
        "overall_mean_rating": round(float(data["rating"].mean()), 4),
        "sample": data[["user_id", "title", "rating", "gender", "age_group"]].head(8).to_dict("records"),
    }
