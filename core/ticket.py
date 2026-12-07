"""Titanic "boarding pass": passengers-like-you statistics and a downloadable PNG ticket (Pillow only)."""
import io
import re

from PIL import Image, ImageDraw, ImageFont

PORTS = {"S": "Southampton", "C": "Cherbourg", "Q": "Queenstown"}
CLASS_NAMES = {1: "FIRST CLASS", 2: "SECOND CLASS", 3: "THIRD CLASS"}


def similar_passengers(records: list, pclass: int, sex: str, age: float, window: float = 10.0) -> dict:
    """How did real passengers with the same class + sex and a similar age fare?"""
    rows = [r for r in records if r.get("Pclass") == pclass and r.get("Sex") == sex
            and r.get("Age") is not None and abs(float(r["Age"]) - age) <= window]
    n = len(rows)
    survived = sum(int(r["Survived"]) for r in rows)
    return {"n": n, "survived": survived, "rate": (survived / n) if n else None, "window": window}


def _font(size: int, bold: bool = False):
    names = ["DejaVuSans-Bold.ttf", "arialbd.ttf"] if bold else ["DejaVuSans.ttf", "arial.ttf"]
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)  # Pillow >= 10.1 scalable fallback
    except TypeError:
        return ImageFont.load_default()


def _ascii(text: str, fallback: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9 .'\-]", "", text or "").strip()
    return (clean or fallback)[:18].upper()


def render_ticket(name: str, pclass: int, sex: str, age: float, embarked: str, prob: float, verdict: str,
                  similar: dict, model: str) -> bytes:
    W, H = 1100, 420
    img = Image.new("RGB", (W, H), "#F6F8FC")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=26, fill="white", outline="#D5DCE8", width=2)
    d.rounded_rectangle((12, 12, W - 12, 100), radius=26, fill="#1E3A8A")
    d.rectangle((12, 70, W - 12, 100), fill="#1E3A8A")
    d.text((44, 30), "RMS TITANIC  -  BOARDING PASS", font=_font(32, True), fill="white")
    d.text((W - 330, 40), CLASS_NAMES.get(pclass, ""), font=_font(22, True), fill="#BFD0FF")

    label, val = _font(15), _font(24, True)
    fields = [("PASSENGER", _ascii(name, "PASSENGER")), ("AGE", f"{age:g}"), ("SEX", sex.upper()),
              ("EMBARKED", PORTS.get(embarked, embarked).upper())]
    for x, (title, text) in zip((44, 400, 500, 650), fields):
        d.text((x, 124), title, font=label, fill="#6B7A90")
        d.text((x, 146), text, font=val, fill="#1B2430")

    # probability bar
    d.text((44, 215), f"SURVIVAL PROBABILITY ({model.upper()})", font=label, fill="#6B7A90")
    bx, by, bw, bh = 44, 242, 560, 34
    d.rounded_rectangle((bx, by, bx + bw, by + bh), radius=17, fill="#E6EBF5")
    color = "#1F9D6B" if prob >= 0.5 else "#D64545"
    fill_w = max(int(bw * prob), 2 * 17 if prob > 0 else 0)
    if fill_w:
        d.rounded_rectangle((bx, by, bx + fill_w, by + bh), radius=17, fill=color)
    d.text((bx + bw + 24, by - 6), f"{prob:.0%}", font=_font(46, True), fill=color)

    d.text((44, 300), verdict.upper(), font=_font(30, True), fill=color)
    if similar.get("n"):
        line = (f"{similar['survived']} of {similar['n']} real passengers like you survived "
                f"({similar['rate']:.0%}).")
    else:
        line = "No comparable passengers in the data."
    d.text((44, 346), line, font=_font(19), fill="#4A5568")
    d.text((44, 376), "Big Data Term Project  -  machine-learning estimate, not a prophecy", font=_font(14), fill="#9AA6B8")

    # perforation + stub
    for y in range(120, H - 30, 18):
        d.ellipse((W - 262, y, W - 254, y + 8), fill="#D5DCE8")
    d.text((W - 225, 150), "SEAT", font=label, fill="#6B7A90")
    d.text((W - 225, 172), f"{pclass}-{int(prob * 99):02d}", font=val, fill="#1B2430")
    d.text((W - 225, 230), "STATUS", font=label, fill="#6B7A90")
    d.text((W - 225, 252), "SAFE" if prob >= 0.5 else "AT RISK", font=_font(24, True), fill=color)

    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()
