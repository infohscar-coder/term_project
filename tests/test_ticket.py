from PIL import Image
import io
from core import benchmark, ticket


def test_ticket_png_and_similar():
    rows = benchmark.titanic_records()
    sim = ticket.similar_passengers(rows, 3, "male", 30)
    assert sim["n"] > 0 and 0 <= sim["rate"] <= 1
    png = ticket.render_ticket("Jack Dawson", 3, "male", 30, "S", 0.12, "Did not survive", sim, "Logistic Regression")
    img = Image.open(io.BytesIO(png))
    assert img.size == (1100, 420)
    # non-latin names must not crash
    ticket.render_ticket("김민수", 1, "female", 22, "C", 0.9, "Survived", {"n": 0, "survived": 0, "rate": None, "window": 10}, "KNN")
