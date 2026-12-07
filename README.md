# AI & Data Analysis Integrated Web Service

Streamlit UI (`frontend/app.py`) + FastAPI backend (`backend/`) + shared engine (`core/`).
Modules: Gemini auto-reply webhook · Titanic 6-model benchmark & EDA · MovieLens EDA (2nd dataset, `wesm/pydata-book`) · ResNet-18 · YOLOv8 · RAG Q&A (chat) · movie recommender (item-based CF on MovieLens 1M, with offline evaluation) · CSV AutoML lab (upload any CSV, five models compared).

**Backend optional:** if `BACKEND_URL` is unset or unreachable (3 s connect timeout), the UI runs the same engine in-process and says so in the sidebar. This is what happens on Streamlit Cloud.

## Setup
```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt   # add -r requirements-dev.txt for tests
copy .env.example .env            # then put your key in .env (git-ignored)
```

## Run
```bash
uvicorn backend.main:app --reload --port 8000     # terminal 1 (API docs: http://localhost:8000/docs)
streamlit run frontend/app.py                     # terminal 2
```
Streamlit alone also works (local engine). Set `BACKEND_URL=http://localhost:8000` in `.env` to use the API.

## Environment variables / Streamlit Secrets
| Name | Purpose |
|---|---|
| `GEMINI_API_KEY` | Gemini key. Without it: template replies / extractive RAG answers (clearly labelled). |
| `GEMINI_MODEL` | Optional, default `gemini-2.5-flash` |
| `BACKEND_URL` | Optional FastAPI URL |

Streamlit Cloud: *App → Settings → Secrets*, e.g. `GEMINI_API_KEY = "..."`.

## Webhook
`POST /webhook/comment` `{comment_id, post_id, author, content}` → 422 if a field is missing/empty; a repeated `comment_id` is returned with `duplicate: true` and **not** reprocessed. Statuses: `pending → processing → completed | failed`. Also: `GET /comments[?status=]`, `GET /comments/{id}`, `POST /comments/{id}/retry`, `GET /errors`, `GET|PUT /settings`.

## Data / models
Datasets download once from `wesm/pydata-book` (3rd-edition/datasets) into `data/` (git-ignored). Optional: put fine-tuned weights at `models/resnet18_catdog.pt` (class 0 = cat, 1 = dog) — otherwise ImageNet ResNet-18 is used. YOLOv8n weights auto-download.

## Tests
```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

## Saved demo results

`demo_results/` holds results computed in advance (Titanic benchmark, MovieLens recommender evaluation, AutoML on the Titanic CSV) as JSON and CSV.
The app's **Load saved demo results** buttons show them instantly, so a demo never waits for training. Regenerate them with:

```
python tools/make_demo_results.py
```

The JSON/CSV files can also be imported into other tools (for example a local n8n workflow) to continue working with the results.

## Module 8: File Summarizer (n8n workflow)

Upload a CSV, JSON or TXT file and get a written summary (size, empty cells, duplicates, notable values). For tables, an optional
target column trains the five AutoML models. Gemini rewrites the text when a key is set in the environment / Streamlit Secrets;
otherwise the built-in summary is used. The page follows the structure of the n8n workflow in `n8n/summarize-data-file.json`
(upload form -> profile -> optional AutoML -> optional Gemini -> summary); the workflow can be downloaded from the page.
Code: `core/summarizer.py`, endpoint `POST /api/summarize`.
