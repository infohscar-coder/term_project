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


MODEL_NAMES = ["KNN", "Logistic Regression", "Naive Bayes", "Decision Tree", "Random Forest", "XGBoost"]
FEATURES = ["Pclass", "Sex", "Age", "SibSp", "Parch", "Fare", "Embarked"]


def _titanic_xy():
    df = load_titanic()
    X = df[FEATURES].copy()
    X["Sex"] = X["Sex"].map({"male": 0, "female": 1})
    X = pd.get_dummies(X, columns=["Embarked"], drop_first=True, dtype=float)  # baseline = Cherbourg
    return X, df["Survived"]


def _pipeline(name):
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), _models()[name])


def run_titanic_benchmark(models=None, test_size=0.2, seed=42) -> dict:
    """{model: {Recall, F1-Score, AUROC, PRAUC}} for the chosen models. Preprocessing is fit on the train split only."""
    names = list(models) if models else list(MODEL_NAMES)
    bad = [n for n in names if n not in MODEL_NAMES]
    if bad:
        raise ValueError(f"Unknown model(s): {', '.join(bad)}. Choose from: {', '.join(MODEL_NAMES)}")
    if not 0.1 <= float(test_size) <= 0.5:
        raise ValueError("test_size must be between 0.1 and 0.5")
    return _benchmark(tuple(names), round(float(test_size), 3), int(seed))


@lru_cache(maxsize=32)
def _benchmark(names, test_size, seed) -> dict:
    from sklearn.metrics import auc, f1_score, precision_recall_curve, recall_score, roc_auc_score
    from sklearn.model_selection import train_test_split

    X, y = _titanic_xy()
    X_tr, X_va, y_tr, y_va = train_test_split(X, y, test_size=test_size, random_state=seed, stratify=y)
    out = {}
    for name in names:
        pipe = _pipeline(name)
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


@lru_cache(maxsize=8)
def _fitted(name):
    X, y = _titanic_xy()
    pipe = _pipeline(name)
    pipe.fit(X, y)
    return pipe, list(X.columns)


def predict_titanic(model, pclass, sex, age, sibsp, parch, fare, embarked) -> dict:
    """Survival probability for one passenger typed in by the user (model trained on all rows)."""
    if model not in MODEL_NAMES:
        raise ValueError(f"Unknown model '{model}'.")
    if int(pclass) not in (1, 2, 3):
        raise ValueError("Passenger class must be 1, 2 or 3.")
    if sex not in ("male", "female"):
        raise ValueError("Sex must be 'male' or 'female'.")
    if embarked not in ("C", "Q", "S"):
        raise ValueError("Embarked must be C, Q or S.")
    if not 0 <= float(age) <= 100:
        raise ValueError("Age must be between 0 and 100.")
    if min(int(sibsp), int(parch)) < 0 or float(fare) < 0:
        raise ValueError("Siblings/spouses, parents/children and fare cannot be negative.")
    pipe, cols = _fitted(model)
    row = {"Pclass": int(pclass), "Sex": 1 if sex == "female" else 0, "Age": float(age), "SibSp": int(sibsp),
           "Parch": int(parch), "Fare": float(fare), "Embarked_Q": float(embarked == "Q"), "Embarked_S": float(embarked == "S")}
    prob = float(pipe.predict_proba(pd.DataFrame([row])[cols])[:, 1][0])
    return {"model": model, "survival_probability": round(prob, 4), "prediction": "Survived" if prob >= 0.5 else "Did not survive"}


def titanic_records() -> list:
    df = load_titanic()
    return df.astype(object).where(df.notna(), None).to_dict("records")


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
    pm = data.groupby(["movie_id", "title", "genres"]).agg(mean_rating=("rating", "mean"), n=("rating", "size")).reset_index()
    gm = data.pivot_table(index="movie_id", columns="gender", values="rating", aggfunc="mean")
    pm = pm.merge(gm.rename(columns={"M": "mean_male", "F": "mean_female"}), left_on="movie_id", right_index=True, how="left")
    pm["year"] = pd.to_numeric(pm["title"].str.extract(r"\((\d{4})\)\s*$")[0], errors="coerce")
    movies_tbl = pm.drop(columns="movie_id").round(3)
    movies_tbl = movies_tbl.astype(object).where(movies_tbl.notna(), None)
    all_genres = (data.assign(genre=data["genres"].str.split("|")).explode("genre")
                  .groupby("genre")["rating"].agg(mean_rating="mean", n="count").reset_index()
                  .sort_values("n", ascending=False).round(4))
    by_age = g("age_group").set_index("age_group").loc[order].reset_index()
    return {
        "source": "wesm/pydata-book @ 3rd-edition/datasets/movielens",
        "sizes": {"users": len(users), "movies": len(movies), "ratings": len(ratings)},
        "rating_dist": data["rating"].value_counts().sort_index().rename_axis("rating").reset_index(name="count").to_dict("records"),
        "mean_by_gender": g("gender").to_dict("records"),
        "mean_by_age": by_age.to_dict("records"),
        "top_genres": genre.to_dict("records"),
        "top_movies": top.to_dict("records"),
        "movies": movies_tbl.to_dict("records"),
        "all_genres": all_genres.to_dict("records"),
        "overall_mean_rating": round(float(data["rating"].mean()), 4),
        "sample": data[["user_id", "title", "rating", "gender", "age_group"]].head(8).to_dict("records"),
    }
