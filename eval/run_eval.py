"""Run the scripted consultations through the whole pipeline and score them.

Resumable: each case is written to app/data/eval_results.json as it finishes,
so a rate-limited run can be continued with the same command.

    python3 eval/run_eval.py              # run whatever is missing
    python3 eval/run_eval.py --ids knee_pain acidity
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api" / "core"))

ENV = ROOT / ".env"
for line in ENV.read_text().splitlines() if ENV.exists() else []:
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.strip().split("=", 1)
        os.environ.setdefault(k, v)

import pipeline  # noqa: E402
from scoring import score  # noqa: E402

CONSULTS = sorted((ROOT / "app" / "data" / "consults").glob("*.json"))
OUT = ROOT / "app" / "data" / "eval_results.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", nargs="*", default=None)
    ap.add_argument("--max-seconds", type=int, default=100)
    args = ap.parse_args()

    existing = json.loads(OUT.read_text()) if OUT.exists() else {"cases": []}
    done = {c["id"] for c in existing["cases"]}

    started_run = time.time()
    for path in CONSULTS:
        data = json.loads(path.read_text())
        cid = data["id"]
        if args.ids and cid not in args.ids:
            continue
        if cid in done or data.get("eval") is False or not any(data.get("gold", {}).values()):
            continue
        if time.time() - started_run > args.max_seconds:
            print("stopping before", cid, "to stay inside the call budget", flush=True)
            break
        turns = [
            {"id": i + 1, "start": 0.0, "end": 0.0, "speaker": t["speaker"], "text": t["text"]}
            for i, t in enumerate(data["turns"])
        ]
        started = time.time()
        try:
            note, meta = pipeline.draft_note(turns)
        except pipeline.PipelineError as exc:
            print(f"{cid}: FAILED {exc}")
            continue
        reviewed = pipeline.review(note, turns)
        result = score(reviewed, data.get("gold", {}))
        cost = pipeline.estimate_cost(0.0, meta["usage"])
        case = {
            "id": cid,
            "title": data["title"],
            "fields_expected": result["expected"],
            "fields_found": result["found"],
            "missed": result["missed"],
            "unsupported": reviewed["counts"].get("check", 0) + reviewed["counts"].get("conflict", 0),
            "conflicts": reviewed["counts"].get("conflict", 0),
            "ok": reviewed["counts"].get("ok", 0),
            "llm_s": meta["llm_s"],
            "cost_inr": cost["inr"],
            "tokens_in": cost["tokens_in"],
            "tokens_out": cost["tokens_out"],
            "wall_s": round(time.time() - started, 1),
        }
        existing["cases"] = [c for c in existing["cases"] if c["id"] != cid] + [case]
        OUT.write_text(json.dumps(existing, indent=1))
        print(f"{cid}: {case['fields_found']}/{case['fields_expected']} fields, {case['unsupported']} to confirm, {case['llm_s']}s", flush=True)
        time.sleep(18)

    cases = existing["cases"]
    if not cases:
        return
    exp = sum(c["fields_expected"] for c in cases)
    found = sum(c["fields_found"] for c in cases)
    summary = {
        "cases": cases,
        "field_recall": round(100.0 * found / exp, 1) if exp else 0.0,
        "unsupported_total": sum(c["unsupported"] for c in cases),
        "median_llm_s": round(statistics.median([c["llm_s"] for c in cases]), 2),
        "avg_cost_inr": round(sum(c["cost_inr"] for c in cases) / len(cases), 2),
        "note": (
            f"{len(cases)} scripted Hinglish consultations, scored against a gold note per case. "
            "Recall counts each expected field (complaint, duration, history, medicine, allergy, vital, "
            "diagnosis, drug with strength and frequency, investigation, follow-up). Unsupported counts lines "
            "the server could not tie to a transcript turn. No audio in this run: the transcript is the script."
        ),
    }
    OUT.write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: v for k, v in summary.items() if k != "cases"}, indent=1))


if __name__ == "__main__":
    main()
