"""Module 8: file summarizer (CSV / JSON / TXT).

The same pipeline as the n8n workflow in `n8n/summarize-data-file.json`:
upload -> profile the data -> (optional) train models with the AutoML engine -> (optional) Gemini writes the text
-> summary. Without a Gemini key the built-in summary is used, so it always works offline.
"""
from __future__ import annotations

import io
import json
import re

import pandas as pd

from core import automl
from core.llm import LLMUnavailable, generate_text, llm_configured

MAX_BYTES = 10 * 1024 * 1024
KINDS = ("csv", "json", "txt")
_STOP = set("the a an and or of to in on at is are was were be been it this that for with as by from not but if so we you i he she they "
            "them his her our your their my me do does did have has had will would can could should may might there here what which who "
            "when where how than then also just into out up down over more most some any all no yes".split())


# ------------------------------------------------------------------ reading
def detect_kind(data: bytes, filename: str) -> str:
    name = (filename or "").lower()
    if name.endswith(".json"):
        return "json"
    if name.endswith(".txt"):
        return "txt"
    if name.endswith(".csv"):
        return "csv"
    head = data[:2000].decode("utf-8", "ignore").lstrip("﻿")
    if head.lstrip().startswith(("[", "{")):
        return "json"
    first = head.split("\n", 1)[0]
    if any(first.count(d) for d in ",;\t|") and "\n" in head:
        return "csv"
    return "txt"


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp949", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Could not decode the file as text.")


def _flat(o: dict) -> dict:
    return {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v) for k, v in o.items()}


def _json_rows(d) -> list[dict]:
    if isinstance(d, list):
        return [_flat(x) if isinstance(x, dict) else {"value": x} for x in d]
    if isinstance(d, dict):
        for v in d.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                return _json_rows(v)
        vals = list(d.values())
        if vals and all(isinstance(v, dict) for v in vals):
            return [{"name": k, **_flat(v)} for k, v in d.items()]
        return [_flat(d)]
    return [{"value": d}]


def read_table(data: bytes, kind: str) -> pd.DataFrame:
    text = _decode(data)
    if kind == "json":
        try:
            rows = _json_rows(json.loads(text))
        except json.JSONDecodeError as e:
            raise ValueError(f"The file is not valid JSON ({e.msg} at line {e.lineno}).") from None
        df = pd.DataFrame(rows)
    else:
        head = text.splitlines()[0] if text.splitlines() else ""
        sep = max(",;\t|", key=head.count)
        try:
            df = pd.read_csv(io.StringIO(text), sep=sep if head.count(sep) else ",")
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as e:
            raise ValueError(f"The file is not a readable CSV ({e}).") from None
    if df.empty:
        raise ValueError("The file has no rows.")
    df.columns = [str(c).strip() or f"column_{i + 1}" for i, c in enumerate(df.columns)]
    return df


# ------------------------------------------------------------------ profiling
def _num(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 1000 else f"{round(float(x), 2):g}"


def profile_table(df: pd.DataFrame) -> dict:
    cols = []
    for c in df.columns:
        s = df[c]
        have = s.dropna()
        p: dict = {"column": c, "missing": int(len(s) - len(have)), "unique": int(have.astype(str).nunique())}
        nums = pd.to_numeric(have, errors="coerce") if len(have) else have
        if len(have) and nums.notna().sum() >= 0.9 * len(have) and not have.map(lambda v: isinstance(v, bool)).all():
            n = nums.dropna()
            p.update(type="number", min=float(n.min()), max=float(n.max()), mean=float(n.mean()), median=float(n.median()))
        else:
            top = have.astype(str).value_counts().head(3)
            p.update(type="text", top=[{"value": str(v)[:40], "count": int(n)} for v, n in top.items()])
        cols.append(p)
    return {
        "rows": int(len(df)), "columns": cols, "empty_cells": int(sum(p["missing"] for p in cols)),
        "duplicate_rows": int(df.astype(str).duplicated().sum()),
        "constant": [p["column"] for p in cols if p["unique"] <= 1 and p["missing"] < len(df)],
    }


def profile_text(text: str) -> dict:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    words = re.findall(r"[\w'-]+", text.lower())
    counts = pd.Series([w for w in words if len(w) > 2 and w not in _STOP]).value_counts().head(8)
    sentences = len(re.findall(r"[^.!?。！？\n]+[.!?。！？]+", text)) or len(lines)
    longest = max(lines, key=len) if lines else ""
    return {"characters": len(text), "words": len(words), "lines": len(lines), "sentences": sentences,
            "top_words": [{"word": w, "count": int(n)} for w, n in counts.items()],
            "first_line": lines[0].strip()[:120] if lines else "", "longest_line": len(longest)}


# ------------------------------------------------------------------ wording
def _rules_table(name: str, p: dict, ko: bool) -> str:
    cols = p["columns"]
    nums = [c for c in cols if c["type"] == "number"]
    txts = [c for c in cols if c["type"] == "text"]
    gaps = sorted((c for c in cols if c["missing"]), key=lambda c: -c["missing"])[:3]
    L = []
    if ko:
        L.append(f"{name}: {p['rows']:,}행, {len(cols)}개 열 (숫자 {len(nums)}, 텍스트 {len(txts)}).")
        L.append(f"비어 있는 칸이 총 {p['empty_cells']:,}개입니다. 가장 많은 열: " + ", ".join(f"{c['column']} ({c['missing']})" for c in gaps) + "."
                 if p["empty_cells"] else "비어 있는 칸이 없습니다.")
        if p["duplicate_rows"]:
            L.append(f"완전히 같은 행이 {p['duplicate_rows']}개 있습니다.")
        if p["constant"]:
            L.append("값이 하나뿐인 열: " + ", ".join(p["constant"]) + ".")
        L += [f"{c['column']}: 최소 {_num(c['min'])}, 중앙값 {_num(c['median'])}, 평균 {_num(c['mean'])}, 최대 {_num(c['max'])}." for c in nums[:4]]
        L += [f"{c['column']}: 가장 흔한 값은 " + ", ".join(f"{t['value']} ({t['count']})" for t in c["top"]) + "." for c in txts if c["unique"] <= 20][:3]
    else:
        L.append(f"{name}: {p['rows']:,} rows and {len(cols)} columns ({len(nums)} numeric, {len(txts)} text).")
        e = p["empty_cells"]
        L.append(f"{e:,} cell{'s are' if e != 1 else ' is'} empty. Most gaps: " + ", ".join(f"{c['column']} ({c['missing']})" for c in gaps) + "."
                 if e else "There are no empty cells.")
        d = p["duplicate_rows"]
        if d:
            L.append(f"{d} row{'s are' if d != 1 else ' is'} exact duplicates.")
        if p["constant"]:
            L.append("Columns with a single value: " + ", ".join(p["constant"]) + ".")
        L += [f"{c['column']}: min {_num(c['min'])}, median {_num(c['median'])}, mean {_num(c['mean'])}, max {_num(c['max'])}." for c in nums[:4]]
        L += [f"{c['column']}: most common values are " + ", ".join(f"{t['value']} ({t['count']})" for t in c["top"]) + "." for c in txts if c["unique"] <= 20][:3]
    return "\n".join(L)


def _rules_text(name: str, p: dict, ko: bool) -> str:
    top = ", ".join(f"{t['word']} ({t['count']})" for t in p["top_words"])
    if ko:
        L = [f"{name}: 글자 {p['characters']:,}개, 단어 {p['words']:,}개, 줄 {p['lines']:,}개, 문장 약 {p['sentences']:,}개.",
             f"첫 줄: \"{p['first_line']}\"", f"자주 나오는 단어: {top}." if top else "", f"가장 긴 줄은 {p['longest_line']}자입니다."]
    else:
        L = [f"{name}: {p['characters']:,} characters, {p['words']:,} words, {p['lines']:,} lines, about {p['sentences']:,} sentences.",
             f"First line: \"{p['first_line']}\"", f"Most frequent words: {top}." if top else "", f"The longest line is {p['longest_line']} characters."]
    return "\n".join(x for x in L if x)


def _ml_line(res: dict, ko: bool) -> str:
    pm = res["primary_metric"]
    best = next((r for r in res["leaderboard"] if r["model"] == res["best_model"]), res["leaderboard"][0])
    top = ", ".join(i["feature"] for i in res.get("importance", [])[:3])
    score = f"{best[pm]:.3f}"
    if ko:
        return f"모델 학습 결과(대상 열: {res['target']}): 가장 좋은 모델은 {res['best_model']}, {pm} = {score}. 가장 영향이 큰 열: {top}."
    return f"Model training (target: {res['target']}): the best model is {res['best_model']} with {pm} = {score}. Most influential columns: {top}."


# ------------------------------------------------------------------ main entry
def summarize_file(data: bytes, filename: str, language: str = "English", target: str | None = None, use_llm: bool = True) -> dict:
    if not data or not data.strip():
        raise ValueError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ValueError("File is too large (max 10 MB).")
    ko = str(language).lower().startswith("k") or str(language).startswith("한")
    kind = detect_kind(data, filename)
    out: dict = {"file": filename, "kind": kind, "language": "Korean" if ko else "English", "ml": None, "ml_note": ""}
    if kind == "txt":
        text = _decode(data)
        prof = profile_text(text)
        out.update(profile=prof, rows=None, columns=None)
        rules, facts, excerpt = _rules_text(filename, prof, ko), {"file": filename, **prof}, text[:3000]
    else:
        df = read_table(data, kind)
        prof = profile_table(df)
        out.update(profile=prof, rows=prof["rows"], columns=len(prof["columns"]), column_names=list(df.columns))
        rules, facts, excerpt = _rules_table(filename, prof, ko), {"file": filename, "rows": prof["rows"], "columns": prof["columns"][:40],
                                                               "duplicate_rows": prof["duplicate_rows"], "empty_cells": prof["empty_cells"]}, ""
        if target:
            if target not in df.columns:
                out["ml_note"] = (f"※ \"{target}\" 열을 찾지 못해 모델 학습은 건너뛰었습니다." if ko
                                  else f"Note: column \"{target}\" was not found, so model training was skipped.")
            else:
                try:
                    res = automl.run_automl(df, target, 0.2, 42)
                    out["ml"] = res
                    facts["model_training"] = {"target": target, "best_model": res["best_model"], "metric": res["primary_metric"],
                                               "top_features": [i["feature"] for i in res.get("importance", [])[:3]]}
                    rules += "\n" + _ml_line(res, ko)
                except ValueError as e:
                    out["ml_note"] = (f"※ 모델 학습을 건너뛰었습니다: {e}" if ko else f"Note: model training was skipped: {e}")
        if out["ml_note"]:
            rules += "\n" + out["ml_note"]
    out["summary"], out["written_by"] = rules, "built-in summary"
    if use_llm and llm_configured():
        prompt = ("You are a data analyst. Write a short, plain-language summary (4 to 8 sentences, no bullet points, no markdown) of the file "
                  "described by these facts. Mention its size, any data quality problems and the most notable things. Use only the facts given; "
                  f"do not invent numbers or causes. Write in {out['language']}.\n\nFACTS (JSON):\n{json.dumps(facts, ensure_ascii=False, default=str)[:14000]}"
                  + (f"\n\nTEXT EXCERPT:\n{excerpt}" if excerpt else ""))
        try:
            out["summary"], out["written_by"] = generate_text(prompt).strip(), "Gemini"
        except LLMUnavailable:
            pass
        except Exception as e:  # noqa: BLE001 - never lose the built-in summary because Gemini failed
            out["written_by"] = f"built-in summary (Gemini did not answer: {str(e)[:100]})"
    return out
