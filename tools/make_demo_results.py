"""Pre-compute the demo results once, so the deployed app can show them instantly.

Run from the project root:  python tools/make_demo_results.py
Writes JSON (used by the app) and CSV (open in Excel / import into n8n) to demo_results/.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from core import automl, benchmark, recommender  # noqa: E402

OUT = ROOT / "demo_results"
OUT.mkdir(exist_ok=True)


def dump(name: str, obj) -> None:
    (OUT / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    bench = benchmark.run_titanic_benchmark(benchmark.MODEL_NAMES, 0.2, 42)
    dump("titanic_benchmark.json", {"test_size": 0.2, "seed": 42, "results": bench})
    pd.DataFrame(bench).T[benchmark.METRICS].rename_axis("model").to_csv(OUT / "titanic_benchmark.csv", encoding="utf-8-sig")

    ev = recommender.evaluate(300, 10, 42)
    dump("recommender_eval.json", {"n_users": 300, "k": 10, "result": ev})

    data = benchmark._ensure(*benchmark.TITANIC).read_bytes()
    res = automl.run_automl(automl.read_csv(data), "Survived", 0.2, 42)
    dump("automl_titanic.json", {"test_size": 0.2, "seed": 42, "result": res})
    pd.DataFrame(res["leaderboard"]).to_csv(OUT / "automl_leaderboard.csv", index=False, encoding="utf-8-sig")
    print("written:", *sorted(p.name for p in OUT.iterdir()), sep="\n  ")


if __name__ == "__main__":
    main()
