"""FastAPI backend. Run:  uvicorn backend.main:app --reload --port 8000"""
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile

from backend.schemas import CommentSchema, SettingsSchema
from core import autoreply, benchmark, rag, vision
from core.llm import llm_configured

app = FastAPI(title="AI Model Management Term Project API")
MAX_UPLOAD = 10 * 1024 * 1024


@app.get("/")
def read_root():
    return {"message": "FastAPI Backend is running successfully!"}


@app.get("/health")
def health():
    return {"status": "ok", "llm_configured": llm_configured()}


# ---------------------------------------------------------------- Auto-reply webhook
@app.post("/webhook/comment")
def handle_comment(data: CommentSchema, background: BackgroundTasks):
    """Validates (422 on missing/empty fields), registers as 'pending', processes in the background.
    A repeated comment_id is NOT processed again: the stored record is returned with duplicate=true."""
    rec, created = autoreply.submit_comment(data.model_dump())
    if created:
        background.add_task(autoreply.run_processing, rec["comment_id"])
    return {"accepted": True, "duplicate": not created, **rec}


@app.get("/comments")
def list_comments(status: str | None = None):
    if status is not None and status not in autoreply.STATUSES:
        raise HTTPException(400, f"status must be one of {autoreply.STATUSES}")
    rows = autoreply.STORE.all()
    return [r for r in rows if status is None or r["status"] == status]


@app.get("/comments/{comment_id}")
def get_comment(comment_id: str):
    rec = autoreply.STORE.get(comment_id)
    if not rec:
        raise HTTPException(404, "comment_id not found")
    return rec


@app.post("/comments/{comment_id}/retry")
def retry(comment_id: str):
    try:
        return autoreply.retry_comment(comment_id)
    except KeyError:
        raise HTTPException(404, "comment_id not found")
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.get("/errors")
def errors():
    return autoreply.STORE.errors


@app.get("/settings")
def get_settings():
    return autoreply.STORE.settings


@app.put("/settings")
def put_settings(s: SettingsSchema):
    try:
        return autoreply.STORE.set_settings(s.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(422, str(e))


# ---------------------------------------------------------------- ML benchmark / EDA
def _run(fn, *a):
    try:
        return fn(*a)
    except benchmark.DatasetUnavailable as e:
        raise HTTPException(503, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"{type(e).__name__}: {e}")


@app.get("/api/titanic/benchmark")
def titanic_benchmark():
    return _run(benchmark.run_titanic_benchmark)


@app.get("/api/titanic/eda")
def titanic_eda():
    return _run(benchmark.titanic_eda)


@app.get("/api/movielens/eda")
def movielens_eda():
    return _run(benchmark.movielens_eda)


# ---------------------------------------------------------------- Vision
async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read()
    if not data:
        raise HTTPException(400, "Uploaded file is empty.")
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File is too large (max 10 MB).")
    return data


@app.post("/api/classify")
async def classify_image(file: UploadFile = File(...)):
    data = await _read_upload(file)
    try:
        return {**vision.classify_image(data), "filename": file.filename}
    except vision.VisionUnavailable as e:
        raise HTTPException(503, str(e))


@app.post("/api/yolo")
async def detect_objects(file: UploadFile = File(...)):
    data = await _read_upload(file)
    try:
        return {**vision.detect_objects(data), "filename": file.filename}
    except vision.VisionUnavailable as e:
        raise HTTPException(503, str(e))


# ---------------------------------------------------------------- RAG
@app.post("/api/rag")
async def rag_qa(file: UploadFile = File(...), question: str = Form(...)):
    data = await _read_upload(file)
    try:
        return rag.answer_question(file.filename or "document.txt", data, question)
    except ValueError as e:
        raise HTTPException(400, str(e))
