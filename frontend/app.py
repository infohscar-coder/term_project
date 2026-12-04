"""Streamlit UI. Talks to the FastAPI backend when BACKEND_URL is set and reachable (short timeouts),
otherwise transparently runs the same engine in-process, so Streamlit Cloud works without a separate server."""
import base64
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # make `core/` importable from frontend/

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests
import streamlit as st

from core import autoreply, benchmark, rag, vision
from core.config import get_secret
from core.llm import llm_configured

BACKEND_URL = (get_secret("BACKEND_URL") or "").strip().rstrip("/")
CONNECT_TIMEOUT, READ_TIMEOUT = 3, 60

st.set_page_config(page_title="AI & Data Analysis Integrated Web Service", layout="wide")


class ApiError(Exception):
    def __init__(self, message, kind="error"):
        super().__init__(message)
        self.kind = kind  # "error" | "warning"


@st.cache_data(ttl=20, show_spinner=False)
def backend_online(url: str) -> bool:
    if not url:
        return False
    try:
        return requests.get(f"{url}/health", timeout=(2, 4)).ok
    except requests.RequestException:
        return False


def call(method, path, local, **kw):
    """Try the backend (short connect timeout); on connection problems fall back to the local engine.
    `local` is a zero-arg callable returning the same JSON-shaped dict the API would."""
    if backend_online(BACKEND_URL):
        try:
            r = requests.request(method, f"{BACKEND_URL}{path}", timeout=(CONNECT_TIMEOUT, READ_TIMEOUT), **kw)
        except requests.RequestException:
            backend_online.clear()  # mark offline, use local engine below
        else:
            if r.ok:
                return r.json()
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text[:300]
            if isinstance(detail, list):  # FastAPI validation errors
                detail = "; ".join(f"{'.'.join(map(str, d.get('loc', [])[1:]))}: {d.get('msg')}" for d in detail)
            raise ApiError(detail, "warning" if r.status_code == 503 else "error")
    try:
        return local()
    except (ValueError, KeyError) as e:
        raise ApiError(str(e))
    except (vision.VisionUnavailable, benchmark.DatasetUnavailable) as e:
        raise ApiError(str(e), "warning")


def show_error(e: ApiError):
    (st.warning if e.kind == "warning" else st.error)(str(e))


def df(records) -> pd.DataFrame:
    return pd.DataFrame(records)


# ------------------------------------------------------------------ sidebar
st.title("🤖 AI & Data Analysis Integrated Web Service")
module = st.sidebar.selectbox("Select AI Module", [
    "1. Gemini Auto-Reply Webhook",
    "2. Titanic ML Benchmark & EDA",
    "3. ResNet-18 Image Classification",
    "4. YOLOv8 Object Detection",
    "5. RAG Document Q&A",
])
with st.sidebar:
    st.divider()
    if BACKEND_URL and backend_online(BACKEND_URL):
        st.success("Backend: online")
    elif BACKEND_URL:
        st.warning("Backend unreachable — using the built-in local engine.")
    else:
        st.info("Backend: not configured (BACKEND_URL). Using the built-in local engine.")
    st.caption("Gemini key: " + ("✅ configured" if llm_configured() else "❌ not set — template/extractive fallbacks are used"))


# ------------------------------------------------------------------ Module 1
def page_autoreply():
    st.header("💬 Gemini Auto-Reply Webhook")
    t_submit, t_queue, t_settings, t_errors = st.tabs(["Submit comment", "Queue & history", "Settings", "Errors"])

    with t_submit:
        if "cid" not in st.session_state:
            st.session_state["cid"] = f"c-{uuid.uuid4().hex[:8]}"
        if st.button("🆕 Generate a new comment_id"):
            st.session_state["cid"] = f"c-{uuid.uuid4().hex[:8]}"
        with st.form("comment_form"):
            c1, c2, c3 = st.columns(3)
            comment_id = c1.text_input("comment_id", key="cid")
            post_id = c2.text_input("post_id", value="post-1")
            author = c3.text_input("author")
            content = st.text_area("content", height=120)
            go = st.form_submit_button("Send to webhook")
        if go:
            payload = dict(comment_id=comment_id, post_id=post_id, author=author, content=content)
            try:
                res = call("POST", "/webhook/comment", lambda: _local_submit(payload), json=payload)
                if res.get("duplicate"):
                    st.info(f"comment_id '{res['comment_id']}' was already received — not processed again.")
                else:
                    st.success("Accepted.")
                st.json({k: res.get(k) for k in ("comment_id", "status", "reply_source", "error")})
                if res.get("ai_reply"):
                    st.markdown("**AI reply**")
                    st.write(res["ai_reply"])
                elif res.get("status") in ("pending", "processing"):
                    st.caption("Still processing — open **Queue & history** and refresh.")
            except ApiError as e:
                show_error(e)

    with t_queue:
        status = st.selectbox("Filter by status", ["all", *autoreply.STATUSES])
        st.button("🔄 Refresh")
        try:
            rows = call("GET", "/comments", lambda: autoreply.STORE.all(),
                        params={"status": status} if status != "all" else None)
            if status != "all":
                rows = [r for r in rows if r["status"] == status]
            if rows:
                d = df(rows)[["comment_id", "post_id", "author", "content", "status", "reply_source", "ai_reply", "error"]]
                st.dataframe(d, width="stretch", hide_index=True)
                c = d["status"].value_counts()
                cols = st.columns(4)
                for col, s in zip(cols, autoreply.STATUSES):
                    col.metric(s, int(c.get(s, 0)))
                failed = [r["comment_id"] for r in rows if r["status"] == "failed"]
                if failed:
                    pick = st.selectbox("Retry a failed comment", failed)
                    if st.button("Retry"):
                        call("POST", f"/comments/{pick}/retry", lambda: autoreply.retry_comment(pick))
                        st.rerun()
            else:
                st.info("No comments yet.")
        except ApiError as e:
            show_error(e)

    with t_settings:
        try:
            cur = call("GET", "/settings", lambda: dict(autoreply.STORE.settings))
            with st.form("settings_form"):
                enabled = st.checkbox("Auto-reply enabled", value=cur["auto_reply_enabled"])
                tone = st.selectbox("Tone", autoreply.TONES, index=autoreply.TONES.index(cur["tone"]))
                lang = st.selectbox("Reply language", autoreply.LANGUAGES, index=autoreply.LANGUAGES.index(cur["language"]))
                max_chars = st.number_input("Max characters", 50, 2000, int(cur["max_chars"]), step=50)
                sig = st.text_input("Signature (optional)", value=cur["signature"])
                if st.form_submit_button("Save settings"):
                    new = dict(auto_reply_enabled=enabled, tone=tone, language=lang, max_chars=int(max_chars), signature=sig)
                    call("PUT", "/settings", lambda: autoreply.STORE.set_settings(new), json=new)
                    st.success("Settings saved.")
        except ApiError as e:
            show_error(e)

    with t_errors:
        try:
            errs = call("GET", "/errors", lambda: list(autoreply.STORE.errors))
            st.dataframe(df(errs), width="stretch", hide_index=True) if errs else st.success("No errors recorded.")
        except ApiError as e:
            show_error(e)


def _local_submit(payload):
    rec, created = autoreply.process_comment(payload)
    return {"accepted": True, "duplicate": not created, **rec}


# ------------------------------------------------------------------ Module 2
def plot_metrics(metrics_df: pd.DataFrame):
    fig, ax = plt.subplots(figsize=(11, 5.5), constrained_layout=True)
    n, width = len(metrics_df.columns), 0.8 / len(metrics_df.columns)
    xs = range(len(metrics_df))
    for i, col in enumerate(metrics_df.columns):
        ax.bar([x + i * width for x in xs], metrics_df[col], width, label=col)
    ax.set_xticks([x + width * (n - 1) / 2 for x in xs])
    ax.set_xticklabels(metrics_df.index, rotation=20, ha="right")
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Score")
    ax.set_title("Titanic: 6-model comparison")
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), frameon=False)  # outside the plot -> no overlap
    return fig


def page_titanic():
    st.header("📊 ML Benchmark & EDA")
    t_bench, t_eda, t_second = st.tabs(["Titanic benchmark", "Titanic EDA", "2nd dataset: MovieLens (pydata-book)"])
    with t_bench:
        st.markdown("Recall, F1-Score, AUROC and PRAUC for 6 models (stratified 80/20 split, preprocessing fit on train only).")
        if st.button("Run Benchmark & Evaluate Models"):
            try:
                with st.spinner("Training models..."):
                    res = call("GET", "/api/titanic/benchmark", benchmark.run_titanic_benchmark)
                m = pd.DataFrame(res).T[benchmark.METRICS]
                st.success("Benchmark completed.")
                st.dataframe(m.style.highlight_max(axis=0, color="lightgreen").format("{:.4f}"), width="stretch")
                st.pyplot(plot_metrics(m), width="stretch")
            except ApiError as e:
                show_error(e)
    with t_eda:
        try:
            eda = call("GET", "/api/titanic/eda", benchmark.titanic_eda)
            c = st.columns(3)
            c[0].metric("Rows", eda["shape"][0]); c[1].metric("Columns", eda["shape"][1])
            c[2].metric("Overall survival", f"{eda['survival_rate']:.1%}")
            a, b = st.columns(2)
            a.subheader("Survival by sex"); a.bar_chart(df(eda["by_sex"]).set_index("Sex")["survival_rate"])
            b.subheader("Survival by class"); b.bar_chart(df(eda["by_class"]).set_index("Pclass")["survival_rate"])
            st.subheader("Missing values"); st.json(eda["missing"])
            st.subheader("Preview"); st.dataframe(df(eda["head"]), width="stretch", hide_index=True)
        except ApiError as e:
            show_error(e)
    with t_second:
        st.markdown("MovieLens 1M from `wesm/pydata-book` (3rd-edition/datasets/movielens) — first load downloads ~24 MB.")
        if st.button("Load & analyse MovieLens"):
            try:
                with st.spinner("Loading dataset..."):
                    st.session_state["ml"] = call("GET", "/api/movielens/eda", benchmark.movielens_eda)
            except ApiError as e:
                show_error(e)
        d = st.session_state.get("ml")
        if d:
            c = st.columns(4)
            for col, (k, v) in zip(c, d["sizes"].items()):
                col.metric(k.title(), f"{v:,}")
            c[3].metric("Mean rating", d["overall_mean_rating"])
            a, b = st.columns(2)
            a.subheader("Rating distribution"); a.bar_chart(df(d["rating_dist"]).set_index("rating")["count"])
            b.subheader("Mean rating by age group"); b.bar_chart(df(d["mean_by_age"]).set_index("age_group")["mean_rating"])
            st.subheader("Mean rating by gender"); st.dataframe(df(d["mean_by_gender"]), hide_index=True)
            st.subheader("Most-rated genres"); st.dataframe(df(d["top_genres"]), width="stretch", hide_index=True)
            st.subheader("Top movies (≥250 ratings)"); st.dataframe(df(d["top_movies"]), width="stretch", hide_index=True)


# ------------------------------------------------------------------ Modules 3 & 4
def _upload(label):
    f = st.file_uploader(label, type=["jpg", "jpeg", "png"])
    return (f.name, f.getvalue(), f.type or "image/jpeg") if f else None


def page_classify():
    st.header("🖼️ ResNet-18 Image Classification (Cat vs. Dog)")
    up = _upload("Upload an image (cat or dog)...")
    if not up:
        return
    left, right = st.columns(2)
    left.image(up[1], caption="Uploaded image", width="stretch")
    if right.button("Classify Image"):
        try:
            with st.spinner("Classifying..."):
                res = call("POST", "/api/classify", lambda: vision.classify_image(up[1]), files={"file": up})
            right.metric("Prediction", res["label"], f"{res['confidence']:.1%} confidence")
            right.progress(res["cat_probability"], text=f"Cat {res['cat_probability']:.1%}")
            right.progress(res["dog_probability"], text=f"Dog {res['dog_probability']:.1%}")
            right.caption(f"Model: {res['model']}")
            right.subheader("Top-5 classes")
            right.dataframe(df(res["top5"]).assign(probability=lambda x: (x["probability"] * 100).round(2).astype(str) + " %"),
                            hide_index=True, width="stretch")
        except ApiError as e:
            show_error(e)


def page_yolo():
    st.header("🔍 YOLOv8 Object Detection")
    up = _upload("Upload an image with objects...")
    if not up:
        return
    conf = st.slider("Confidence threshold", 0.05, 0.95, 0.25, 0.05)
    if st.button("Run Object Detection"):
        try:
            with st.spinner("Running YOLOv8..."):
                res = call("POST", "/api/yolo", lambda: vision.detect_objects(up[1], conf), files={"file": up})
            res["detections"] = [d for d in res["detections"] if d["confidence"] >= conf]
            res["count"] = len(res["detections"])
            a, b = st.columns(2)
            a.image(up[1], caption="Original", width="stretch")
            if res.get("annotated_png_b64"):
                b.image(base64.b64decode(res["annotated_png_b64"]), caption="Detections", width="stretch")
            else:
                b.info("Annotated image not available — see the table below.")
            m = st.columns(3)
            m[0].metric("Objects found", res["count"]); m[1].metric("Distinct classes", len(res["summary"]))
            m[2].metric("Model", res["model"])
            if res["detections"]:
                s1, s2 = st.columns([1, 2])
                s1.subheader("Counts"); s1.dataframe(pd.Series(res["summary"], name="count").rename_axis("class").reset_index(), hide_index=True)
                s2.subheader("Detections"); s2.dataframe(df(res["detections"]), hide_index=True, width="stretch")
            else:
                st.info("No objects detected at this threshold. Try lowering it.")
        except ApiError as e:
            show_error(e)


# ------------------------------------------------------------------ Module 5
def page_rag():
    st.header("📚 RAG Document Q&A")
    doc = st.file_uploader("Upload reference document (TXT/PDF)", type=["txt", "pdf"])
    q = st.text_input("Ask a question about the document")
    if st.button("Get AI Answer"):
        if not doc or not q.strip():
            st.warning("Please upload a document and enter a question.")
            return
        data = doc.getvalue()
        try:
            with st.spinner("Retrieving context and answering..."):
                res = call("POST", "/api/rag", lambda: rag.answer_question(doc.name, data, q),
                           files={"file": (doc.name, data, doc.type or "text/plain")}, data={"question": q})
            (st.success if res["grounded"] else st.warning)("Answer" if res["grounded"] else "Not found in the document")
            st.write(res["answer"])
            st.caption(f"Mode: {res['mode']} · chunks searched: {res['n_chunks']}")
            if res["sources"]:
                with st.expander(f"Retrieved context ({len(res['sources'])})"):
                    for i, s in enumerate(res["sources"], 1):
                        st.markdown(f"**[{i}]** relevance {s['score']}")
                        st.text(s["text"])
        except ApiError as e:
            show_error(e)


{"1. Gemini Auto-Reply Webhook": page_autoreply, "2. Titanic ML Benchmark & EDA": page_titanic,
 "3. ResNet-18 Image Classification": page_classify, "4. YOLOv8 Object Detection": page_yolo,
 "5. RAG Document Q&A": page_rag}[module]()
