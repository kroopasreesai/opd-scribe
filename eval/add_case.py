"""Turn a transcript or a recording into a draft test case.

    python3 eval/add_case.py kidney_stone "Kidney stone" --transcript stone.txt
    python3 eval/add_case.py kidney_stone "Kidney stone" --audio stone.mp3

Then open the file it writes, correct the turns and speakers, fill in "gold" by
hand, and run eval/update.py. Everything in a case is published on deploy, so
use made-up consultations only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "api" / "core"))
CONSULTS = ROOT / "app" / "data" / "consults"

EMPTY_GOLD = {
    "complaint": [], "duration": "", "past_medical": [], "current_medication": [],
    "allergy": [], "vitals": [], "diagnosis": [], "prescription": [],
    "investigations": [], "follow_up": [],
}
LABEL = re.compile(r"^(doctor|patient|attendant)\s*:\s*(.+)$", re.I)


def load_env() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.strip().split("=", 1)
                os.environ.setdefault(key, value)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id", help="lowercase letters, digits and underscores")
    ap.add_argument("title")
    source = ap.add_mutually_exclusive_group(required=True)
    source.add_argument("--transcript", type=Path, help="text file, one turn per line, optionally 'Doctor: ...'")
    source.add_argument("--audio", type=Path, help="recording, sent to Groq for transcription")
    args = ap.parse_args()

    if not re.fullmatch(r"[a-z0-9_]+", args.id):
        ap.error("id may only use lowercase letters, digits and underscores")
    out = CONSULTS / f"{args.id}.json"
    if out.exists():
        ap.error(f"{out} already exists")

    if args.audio:
        turns = None
    else:
        turns = []
        for line in args.transcript.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            m = LABEL.match(line)
            turns.append({"speaker": m.group(1).lower(), "text": m.group(2)} if m else {"speaker": "unknown", "text": line})

    if turns is None or any(t["speaker"] == "unknown" for t in turns):
        load_env()
        import pipeline

        try:
            if turns is None:
                turns = pipeline.transcribe(str(args.audio))["turns"]
            else:
                for i, turn in enumerate(turns, start=1):
                    turn["id"] = i
            given = {t["id"]: t["speaker"] for t in turns if t["speaker"] != "unknown"}
            turns, _ = pipeline.attribute_roles(turns)
        except pipeline.PipelineError as exc:
            sys.exit(str(exc))
        for turn in turns:
            turn["speaker"] = given.get(turn["id"], turn["speaker"])
    if not turns:
        sys.exit("no turns found")

    orders = [json.loads(p.read_text(encoding="utf-8")).get("order", 0) for p in CONSULTS.glob("*.json")]
    case = {
        "id": args.id,
        "title": args.title,
        "blurb": "",
        "patient": {"name": "Demo patient"},
        "turns": [{"speaker": t["speaker"], "text": t["text"]} for t in turns],
        "gold": EMPTY_GOLD,
        "order": max(orders, default=0) + 1,
    }
    out.write_text(json.dumps(case, indent=1, ensure_ascii=False), encoding="utf-8")
    unknown = sum(t["speaker"] == "unknown" for t in turns)
    print(f"wrote {out.relative_to(ROOT)} with {len(turns)} turns" + (f", {unknown} with unknown speaker" if unknown else ""))
    print('now check the turns, fill in "gold" by hand, then run: python3 eval/update.py')


if __name__ == "__main__":
    main()
