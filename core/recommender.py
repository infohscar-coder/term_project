"""Module 6 - movie recommender: item-based collaborative filtering on MovieLens 1M (wesm/pydata-book).

Method: user-mean-centred ratings -> item-item cosine similarity (adjusted cosine), shrunk by the number of
co-raters so rarely co-rated pairs do not dominate. A user's liked/disliked movies vote for similar movies.
An offline leave-one-out evaluation (vs. a popularity baseline) is included so the quality is measurable."""
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy import sparse

from core.benchmark import MOVIELENS, _ensure

MIN_RATINGS = 100   # only movies with enough ratings get stable similarities
SHRINK = 50.0       # similarity *= co_raters / (co_raters + SHRINK)
NEUTRAL = 3.0       # ratings above this are "likes", below are "dislikes"


@lru_cache(maxsize=1)
def _model() -> dict:
    movies = pd.read_csv(_ensure(*MOVIELENS["movies"]), sep="::", engine="python", header=None, encoding="latin-1",
                         names=["movie_id", "title", "genres"])
    # '::' on 1M rows is slow with the python engine -> split on ':' with the C engine (same trick as benchmark.py)
    r = pd.read_csv(_ensure(*MOVIELENS["ratings"]), sep=":", header=None, usecols=[0, 2, 4], encoding="latin-1",
                    names=["user_id", "movie_id", "rating"])
    counts = r.groupby("movie_id")["rating"].transform("size")
    r = r[counts >= MIN_RATINGS].copy()
    r["centered"] = r["rating"] - r.groupby("user_id")["rating"].transform("mean")

    users = pd.Categorical(r["user_id"])
    items = pd.Categorical(r["movie_id"])
    shape = (len(users.categories), len(items.categories))
    M = sparse.csr_matrix((r["centered"].to_numpy(np.float32), (users.codes, items.codes)), shape=shape)
    B = sparse.csr_matrix((np.ones(len(r), np.float32), (users.codes, items.codes)), shape=shape)
    norm = np.sqrt(np.asarray(M.multiply(M).sum(axis=0)).ravel()) + 1e-9
    Mn = M @ sparse.diags(1.0 / norm)
    sim = (Mn.T @ Mn).toarray().astype(np.float32)
    co = (B.T @ B).toarray().astype(np.float32)
    sim *= co / (co + SHRINK)
    np.fill_diagonal(sim, 0.0)

    ids = np.asarray(items.categories)
    meta = movies.set_index("movie_id").loc[ids].reset_index()
    stats = r.groupby("movie_id")["rating"].agg(mean_rating="mean", n="size").loc[ids].reset_index(drop=True)
    meta = pd.concat([meta, stats], axis=1)
    meta["year"] = pd.to_numeric(meta["title"].str.extract(r"\((\d{4})\)\s*$")[0], errors="coerce")
    return {"sim": sim, "meta": meta, "title_index": {t: i for i, t in enumerate(meta["title"])},
            "ratings": r[["user_id", "movie_id", "rating"]], "item_pos": {m: i for i, m in enumerate(ids)}}


def catalog() -> list:
    """Movies the recommender knows (most popular first)."""
    m = _model()["meta"].sort_values("n", ascending=False)
    out = m[["title", "genres", "year", "mean_rating", "n"]].round(3)
    return out.astype(object).where(out.notna(), None).to_dict("records")


def recommend(liked: list, n: int = 10, genres: list | None = None, min_ratings: int = MIN_RATINGS,
              year_from: int | None = None, year_to: int | None = None) -> dict:
    """liked = [{"title": str, "rating": 1..5}, ...]. Returns ranked recommendations with explanations."""
    m = _model()
    if not liked:
        raise ValueError("Pick at least one movie you have an opinion about.")
    if not 1 <= int(n) <= 50:
        raise ValueError("The number of recommendations must be between 1 and 50.")
    seeds, weights, seen = [], [], set()
    for item in liked:
        title, rating = item.get("title"), float(item.get("rating", 0))
        if title not in m["title_index"]:
            raise ValueError(f"Unknown movie '{title}'. Choose titles from the list (movies with >= {MIN_RATINGS} ratings).")
        if not 1 <= rating <= 5:
            raise ValueError("Ratings must be between 1 and 5.")
        if title in seen:
            continue
        seen.add(title)
        seeds.append(m["title_index"][title])
        weights.append(rating - NEUTRAL)
    if not any(abs(w) > 0 for w in weights):
        raise ValueError("All your ratings are neutral (3). Rate at least one movie above or below 3.")

    contrib = m["sim"][seeds].T * np.asarray(weights, np.float32)      # items x seeds
    score = contrib.sum(axis=1)
    meta = m["meta"]
    mask = meta["n"].to_numpy() >= min_ratings
    mask[seeds] = False
    if genres:
        mask &= meta["genres"].apply(lambda g: all(x in g.split("|") for x in genres)).to_numpy()
    if year_from is not None:
        mask &= (meta["year"] >= year_from).to_numpy()
    if year_to is not None:
        mask &= (meta["year"] <= year_to).to_numpy()
    score = np.where(mask, score, -np.inf)
    order = [i for i in np.argsort(-score)[: int(n)] if np.isfinite(score[i]) and score[i] > 0]
    top = float(score[order[0]]) if order else 1.0
    seed_titles = meta["title"].iloc[seeds].tolist()
    recs = []
    for i in order:
        driver = int(np.argmax(contrib[i]))
        recs.append({"title": meta["title"].iloc[i], "genres": meta["genres"].iloc[i],
                     "year": None if pd.isna(meta["year"].iloc[i]) else int(meta["year"].iloc[i]),
                     "match": round(100 * float(score[i]) / top, 1),
                     "avg_rating": round(float(meta["mean_rating"].iloc[i]), 2), "n_ratings": int(meta["n"].iloc[i]),
                     "because_you_liked": seed_titles[driver]})
    return {"recommendations": recs, "n_seeds": len(seeds), "candidates": int(mask.sum()),
            "note": "" if recs else "No movie matched these filters. Relax the genre/year/minimum-ratings filters."}


def evaluate(n_users: int = 300, k: int = 10, seed: int = 42) -> dict:
    """Leave-one-out: hide one movie a user rated >= 4, recommend from their other likes, check if it is in the top k.
    Compared with a 'recommend the most popular unseen movies' baseline."""
    if not 50 <= int(n_users) <= 2000 or not 1 <= int(k) <= 50:
        raise ValueError("n_users must be 50-2000 and k 1-50.")
    m = _model()
    sim, pos = m["sim"], m["item_pos"]
    popularity = m["meta"]["n"].to_numpy(dtype=np.float32)
    rng = np.random.default_rng(seed)
    r = m["ratings"]
    liked_counts = r[r["rating"] >= 4].groupby("user_id").size()
    eligible = liked_counts[liked_counts >= 8].index.to_numpy()
    users = rng.choice(eligible, size=min(int(n_users), len(eligible)), replace=False)
    by_user = {u: g for u, g in r[r["user_id"].isin(users)].groupby("user_id")}
    hits = base_hits = 0
    for u in users:
        g = by_user[u]
        idx = np.array([pos[x] for x in g["movie_id"]])
        rate = g["rating"].to_numpy(dtype=np.float32)
        liked = np.where(rate >= 4)[0]
        hidden = rng.choice(liked)
        keep = np.array([j for j in range(len(idx)) if j != hidden])
        w = rate[keep] - NEUTRAL
        score = (sim[idx[keep]].T * w).sum(axis=1)
        seen = idx[keep]
        score[seen] = -np.inf
        pop = popularity.copy()
        pop[seen] = -np.inf
        target = idx[hidden]
        hits += int(target in np.argpartition(-score, k)[:k])
        base_hits += int(target in np.argpartition(-pop, k)[:k])
    n = len(users)
    return {"users_tested": int(n), "k": int(k), "hit_rate": round(hits / n, 4), "popularity_baseline_hit_rate": round(base_hits / n, 4),
            "lift": round((hits / max(base_hits, 1)), 2),
            "explanation": f"For {n} real users one liked movie was hidden; the recommender placed it in its top {k} "
                           f"{hits / n:.1%} of the time versus {base_hits / n:.1%} for simply recommending popular movies."}
