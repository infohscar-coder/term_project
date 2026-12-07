import pytest

from core import summarizer as S
from tests.test_frontend import _click, _page

CSV = b"city,temp,rain\nSeoul,3.5,0\nBusan,7.1,2\nSeoul,2.0,\nSeoul,3.5,0\n"


def test_csv_summary_counts():
    r = S.summarize_file(CSV, "w.csv")
    assert r["kind"] == "csv" and r["rows"] == 4 and r["columns"] == 3
    assert r["profile"]["empty_cells"] == 1 and r["profile"]["duplicate_rows"] == 1
    assert "4 rows and 3 columns" in r["summary"]


def test_json_and_korean():
    r = S.summarize_file(b'[{"a":1,"b":"x"},{"a":2,"b":"y"}]', "d.json", "한국어")
    assert r["kind"] == "json" and r["language"] == "Korean" and "2행" in r["summary"]


def test_txt_summary():
    r = S.summarize_file(b"Hello world. Data data data!\nSecond line here.", "n.txt")
    assert r["kind"] == "txt" and r["profile"]["words"] == 8


def test_automl_on_target():
    rows = "\n".join(f"{i},{i % 7},{'a' if i % 2 else 'b'},{int(i % 7 > 3)}" for i in range(80))
    r = S.summarize_file(("x,y,z,t\n" + rows).encode(), "m.csv", target="t")
    assert r["ml"] and "Model training" in r["summary"]


def test_missing_target_and_small_data_are_notes_not_errors():
    assert "not found" in S.summarize_file(CSV, "w.csv", target="nope")["ml_note"]
    assert "skipped" in S.summarize_file(CSV, "w.csv", target="rain")["ml_note"]


@pytest.mark.parametrize("data,name", [(b"", "a.csv"), (b"{{{", "a.json")])
def test_bad_input_raises_value_error(data, name):
    with pytest.raises(ValueError):
        S.summarize_file(data, name)


def test_page_sample_flow():
    at = _page("8. File Summarizer (n8n)")
    assert not at.exception
    at = _click(at, "Try: Titanic CSV")
    at = _click(at, "Summarize")
    assert not at.exception
    assert any(m.label == "Rows" for m in at.metric)
