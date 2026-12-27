"""Score any new cases and rebuild the bundle Vercel serves. Deploy afterwards."""
from __future__ import annotations

import json
import sys

import build_bundle
import run_eval


def main() -> None:
    sys.argv = [sys.argv[0]]
    run_eval.main()

    done = set()
    if run_eval.OUT.exists():
        done = {c["id"] for c in json.loads(run_eval.OUT.read_text())["cases"]}
    missing = []
    for path in run_eval.CONSULTS:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("eval") is False or data["id"] in done:
            continue
        if not any(data.get("gold", {}).values()):
            sys.exit(f'{data["id"]}: "gold" is empty. Fill it in, then run again. Bundle not rebuilt.')
        missing.append(data["id"])
    if missing:
        sys.exit(f"not scored yet: {', '.join(missing)}. Run again. Bundle not rebuilt.")

    build_bundle.main()
    print("to publish: vercel deploy --prod")


if __name__ == "__main__":
    main()
