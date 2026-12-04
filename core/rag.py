"""Document Q&A: read TXT/PDF -> chunk -> TF-IDF retrieval -> grounded answer (Gemini or extractive)."""
import io
import re

import numpy as np

from core.llm import LLMUnavailable, generate_text

NOT_FOUND = "The document does not contain this information."
MAX_BYTES = 10 * 1024 * 1024


def read_document(filename: str, data: bytes) -> str:
    if not data:
        raise ValueError("The uploaded file is empty.")
    if len(data) > MAX_BYTES:
        raise ValueError("File is too large (max 10 MB).")
    if filename.lower().endswith(".pdf"):
        try:
            from pypdf import PdfReader
        except ImportError as e:
            raise ValueError("PDF support needs the 'pypdf' package.") from e
        try:
            text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"Could not read the PDF: {e}") from e
    else:
        text = None
        for enc in ("utf-8-sig", "cp949", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    if not text or not text.strip():
        raise ValueError("No readable text found in the document (scanned PDFs need OCR).")
    return text


def chunk_text(text: str, size: int = 700, overlap: int = 120) -> list:
    text = re.sub(r"[ \t]+", " ", text).strip()
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(cur) + len(p) + 1 <= size:
            cur = f"{cur}\n{p}".strip()
            continue
        if cur:
            chunks.append(cur)
        while len(p) > size:  # very long paragraph -> sliding window
            chunks.append(p[:size])
            p = p[size - overlap:]
        cur = p
    if cur:
        chunks.append(cur)
    return chunks


def _split_sentences(t: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?。])\s+|\n+", t) if len(s.strip()) > 8]


_STOP = set("a an the is are was were be been do does did i you he she it we they my your his her its our their "
            "of in on at to for from by with and or but not what who whom when where which why how many much "
            "have has had can could will would should this that these those there about into than then".split())


def _stems(question: str) -> list:
    out = []
    for t in re.findall(r"\w+", question.lower()):
        if t in _STOP or (len(t) < 2 and not re.search(r"[\u3131-\uD79D]", t)):
            continue
        if re.search(r"[\uAC00-\uD7A3]", t):  # Korean: drop trailing particles by keeping the first 2 syllables
            out.append(t[:2] if len(t) > 2 else t)
        else:
            out.append(t[:5] if len(t) > 5 else t)
    return out


def _coverage(stems: list, text: str) -> float:
    if not stems:
        return 0.0
    low = text.lower()
    return sum(st in low for st in stems) / len(stems)


def answer_question(filename: str, data: bytes, question: str, top_k: int = 3) -> dict:
    from sklearn.feature_extraction.text import TfidfVectorizer

    question = (question or "").strip()
    if not question:
        raise ValueError("Please enter a question.")
    text = read_document(filename, data)
    chunks = chunk_text(text)
    stems = _stems(question)
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
    M = vec.fit_transform(chunks)
    sims = (M @ vec.transform([question]).T).toarray().ravel()
    cov = np.array([_coverage(stems, c) for c in chunks])
    score = 0.5 * sims + 0.5 * cov  # char n-grams rank; keyword coverage guards against unrelated questions
    order = [int(i) for i in np.argsort(-score)[:top_k] if cov[i] > 0]
    sources = [{"chunk": i, "score": round(float(score[i]), 3), "text": chunks[i]} for i in order]
    base = {"document": filename, "question": question, "n_chunks": len(chunks), "sources": sources}

    if not order or cov[order[0]] < 0.3:
        return {**base, "sources": [], "answer": NOT_FOUND, "grounded": False, "mode": "no-relevant-context"}

    context = "\n\n".join(f"[{i + 1}] {s['text']}" for i, s in enumerate(sources))
    prompt = (
        "Answer the question using ONLY the context below. If the context does not contain the answer, "
        f"reply exactly: \"{NOT_FOUND}\" Do not use outside knowledge. Answer in the question's language. "
        f"Be concise and cite chunk numbers like [1].\n\nContext:\n{context}\n\nQuestion: {question}"
    )
    try:
        ans = generate_text(prompt)
        return {**base, "answer": ans, "grounded": NOT_FOUND not in ans, "mode": "gemini"}
    except LLMUnavailable as e:
        note = str(e)
    except Exception as e:  # noqa: BLE001
        note = f"Gemini call failed: {e}"

    # Extractive fallback: the best-matching sentences from retrieved chunks; nothing is invented.
    sents = [s for src in sources for s in _split_sentences(src["text"])]
    if sents:
        ss = (vec.transform(sents) @ vec.transform([question]).T).toarray().ravel()
        sc = [(0.5 * ss[i] + 0.5 * _coverage(stems, sents[i]), i) for i in range(len(sents)) if _coverage(stems, sents[i]) > 0]
        pick = [sents[i] for _, i in sorted(sc, reverse=True)[:2]]
        if pick:
            return {**base, "answer": " ".join(pick), "grounded": True, "mode": f"extractive ({note})"}
    return {**base, "answer": NOT_FOUND, "grounded": False, "mode": f"extractive ({note})"}
