"""Module 7 - bring-your-own-CSV AutoML: profile a dataset, infer the task, race several models on a hold-out split."""
import io
import time

import numpy as np
import pandas as pd

MAX_ROWS = 50_000
MIN_ROWS = 30
MAX_CAT_LEVELS = 30


def read_csv(data: bytes) -> pd.DataFrame:
    if not data.strip():
        raise ValueError("The file is empty.")
    last = None
    for enc in ("utf-8-sig", "cp949", "latin-1"):
        try:
            head = data.decode(enc).splitlines()[0]
        except UnicodeDecodeError as e:
            last = e
            continue
        sep = max(",;\t|", key=head.count)
        if head.count(sep) == 0:
            raise ValueError("The CSV needs at least two columns (features and a target) separated by , ; tab or |.")
        try:
            df = pd.read_csv(io.BytesIO(data), encoding=enc, sep=sep)
            break
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as e:
            last = e
    else:
        raise ValueError(f"Could not read this file as CSV ({last}).")
    df.columns = [str(c).strip() for c in df.columns]
    if df.shape[1] < 2:
        raise ValueError("The CSV needs at least two columns (features and a target).")
    if len(df) > MAX_ROWS:
        df = df.sample(MAX_ROWS, random_state=42).reset_index(drop=True)
    return df


def profile(df: pd.DataFrame) -> dict:
    cols = []
    for c in df.columns:
        s = df[c]
        cols.append({"column": c, "type": "numeric" if pd.api.types.is_numeric_dtype(s) else "text/category",
                     "missing": int(s.isna().sum()), "unique": int(s.nunique(dropna=True)),
                     "task_if_target": infer_task(s.dropna()) if s.notna().any() else "classification",
                     "example": None if s.dropna().empty else str(s.dropna().iloc[0])[:40]})
    return {"rows": int(len(df)), "columns": int(df.shape[1]), "missing_cells": int(df.isna().sum().sum()), "schema": cols}


def infer_task(y: pd.Series) -> str:
    if not pd.api.types.is_numeric_dtype(y) or y.nunique(dropna=True) <= 10:
        return "classification"
    return "regression"


def _split_features(X: pd.DataFrame):
    num, cat, dropped = [], [], []
    n = len(X)
    for c in X.columns:
        s = X[c]
        if s.nunique(dropna=True) <= 1:
            dropped.append((c, "constant"))
        elif pd.api.types.is_integer_dtype(s) and s.nunique() == n and n > MIN_ROWS:
            dropped.append((c, "every value is different - looks like an ID"))
        elif pd.api.types.is_numeric_dtype(s):
            num.append(c)
        elif s.nunique(dropna=True) > MAX_CAT_LEVELS or s.nunique() > 0.9 * n:
            dropped.append((c, f"too many distinct text values (> {MAX_CAT_LEVELS}) - looks like an ID or free text"))
        else:
            cat.append(c)
    return num, cat, dropped


def _models(task: str):
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.linear_model import LogisticRegression, Ridge
    from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
    from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor
    from xgboost import XGBClassifier, XGBRegressor

    if task == "classification":
        return {"Logistic Regression": LogisticRegression(max_iter=2000), "KNN": KNeighborsClassifier(),
                "Decision Tree": DecisionTreeClassifier(random_state=42, max_depth=8),
                "Random Forest": RandomForestClassifier(random_state=42, n_estimators=150, n_jobs=1),
                "XGBoost": XGBClassifier(eval_metric="logloss", random_state=42, n_jobs=1, n_estimators=150)}
    return {"Ridge": Ridge(), "KNN": KNeighborsRegressor(),
            "Decision Tree": DecisionTreeRegressor(random_state=42, max_depth=8),
            "Random Forest": RandomForestRegressor(random_state=42, n_estimators=150, n_jobs=1),
            "XGBoost": XGBRegressor(random_state=42, n_jobs=1, n_estimators=150)}


def run_automl(df: pd.DataFrame, target: str, test_size: float = 0.2, seed: int = 42) -> dict:
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.inspection import permutation_importance
    from sklearn.metrics import (accuracy_score, f1_score, mean_absolute_error, r2_score, roc_auc_score)
    from sklearn.model_selection import train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import LabelEncoder, OneHotEncoder, StandardScaler

    if target not in df.columns:
        raise ValueError(f"Target column '{target}' not found.")
    if not 0.1 <= float(test_size) <= 0.5:
        raise ValueError("test_size must be between 0.1 and 0.5.")
    d = df.dropna(subset=[target]).reset_index(drop=True)
    dropped_rows = len(df) - len(d)
    if len(d) < MIN_ROWS:
        raise ValueError(f"Need at least {MIN_ROWS} rows with a target value (found {len(d)}).")
    y_raw, X = d[target], d.drop(columns=[target])
    task = infer_task(y_raw)
    num, cat, dropped = _split_features(X)
    if not num and not cat:
        raise ValueError("No usable feature columns (all constant, ID-like or free-text).")
    X = X[num + cat]

    if task == "classification":
        y_raw = y_raw.astype(str)
        counts = y_raw.value_counts()
        if len(counts) < 2:
            raise ValueError("The target has only one class.")
        if counts.min() < 2:
            keep = counts[counts >= 2].index
            if len(keep) < 2:
                raise ValueError("Each class needs at least 2 rows.")
            mask = y_raw.isin(keep)
            X, y_raw = X[mask].reset_index(drop=True), y_raw[mask].reset_index(drop=True)
        le = LabelEncoder()
        y = le.fit_transform(y_raw)
        classes = [str(c) for c in le.classes_]
        stratify = y
    else:
        y, classes, stratify = y_raw.astype(float).to_numpy(), None, None

    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=float(test_size), random_state=int(seed), stratify=stratify)
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), num),
        ("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")),
                          ("oh", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat)])
    binary = task == "classification" and len(classes) == 2
    rows, fitted = [], {}
    for name, model in _models(task).items():
        t0 = time.time()
        pipe = Pipeline([("pre", pre), ("model", model)])
        try:
            pipe.fit(Xtr, ytr)
            pred = pipe.predict(Xte)
            if task == "classification":
                avg = "binary" if binary else "macro"
                row = {"model": name, "Accuracy": accuracy_score(yte, pred), "F1": f1_score(yte, pred, average=avg, zero_division=0)}
                try:
                    proba = pipe.predict_proba(Xte)
                    row["AUROC"] = roc_auc_score(yte, proba[:, 1]) if binary else roc_auc_score(yte, proba, multi_class="ovr", average="macro", labels=list(range(len(classes))))
                except ValueError:
                    row["AUROC"] = np.nan
            else:
                row = {"model": name, "R2": r2_score(yte, pred), "RMSE": float(np.sqrt(np.mean((yte - pred) ** 2))), "MAE": mean_absolute_error(yte, pred)}
            row["seconds"] = time.time() - t0
            rows.append(row)
            fitted[name] = pipe
        except Exception as e:  # one failing model must not kill the whole run
            rows.append({"model": name, "error": str(e)[:120]})
    ok = [r for r in rows if "error" not in r]
    if not ok:
        raise ValueError("No model could be trained on this data: " + "; ".join(r.get("error", "") for r in rows))
    primary = "F1" if task == "classification" else "R2"
    ok.sort(key=lambda r: -(r[primary] if not np.isnan(r[primary]) else -1e9))
    best = ok[0]["model"]
    for i, r in enumerate(ok, 1):
        r["rank"] = i
    perm = permutation_importance(fitted[best], Xte, yte, n_repeats=3, random_state=int(seed), n_jobs=1,
                                  scoring="f1_macro" if task == "classification" else "r2")
    imp = (pd.DataFrame({"feature": X.columns, "importance": perm.importances_mean}).sort_values("importance", ascending=False)
           .round(4).to_dict("records"))
    clean = lambda r: {k: (None if isinstance(v, float) and np.isnan(v) else (round(v, 4) if isinstance(v, float) else v)) for k, v in r.items()}
    base = (float(pd.Series(ytr).value_counts(normalize=True).max()) if task == "classification" else 0.0)
    return {"task": task, "target": target, "classes": classes, "primary_metric": primary, "best_model": best,
            "leaderboard": [clean(r) for r in ok] + [clean(r) for r in rows if "error" in r],
            "importance": imp, "features_used": {"numeric": num, "categorical": cat},
            "dropped_columns": [{"column": c, "reason": why} for c, why in dropped],
            "split": {"train": int(len(Xtr)), "test": int(len(Xte)), "dropped_rows_missing_target": int(dropped_rows)},
            "majority_baseline_accuracy": round(base, 4) if task == "classification" else None}


def summarize(res: dict) -> str:
    """Plain-language summary built only from the computed numbers (no LLM needed)."""
    top = res["leaderboard"][0]
    pm = res["primary_metric"]
    head = (f"This is a {res['task']} problem (target: {res['target']}). On {res['split']['test']} held-out rows, "
            f"{res['best_model']} scored best with {pm} = {top[pm]:.3f}.")
    if res["task"] == "classification" and res["majority_baseline_accuracy"] is not None:
        head += f" Always guessing the most common class would reach {res['majority_baseline_accuracy']:.1%} accuracy, so compare against that."
    if res["importance"]:
        feats = ", ".join(f["feature"] for f in res["importance"][:3] if f["importance"] > 0) or "none stood out"
        head += f" The most influential features were: {feats}."
    if res["dropped_columns"]:
        head += f" {len(res['dropped_columns'])} column(s) were ignored (see the list)."
    return head
