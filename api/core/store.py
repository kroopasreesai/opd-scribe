"""Shared list of attested consultations, in Upstash Redis over its REST API.

Anyone can read, add and delete; there is no sign-in. So every entry is rebuilt
from known fields before it is stored. Without a database
configured the app keeps the list in each browser instead.
"""
from __future__ import annotations

import json
import math
import os
import time
import uuid
from typing import Any, Dict, List

import httpx

KEY = "opd:sessions"
KEEP = 50
MAX_BYTES = 200_000


class StoreError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _env(*names: str) -> str:
    return next((os.environ[n] for n in names if os.environ.get(n)), "")


def _url() -> str:
    return _env("KV_REST_API_URL", "UPSTASH_REDIS_REST_URL")


def _token() -> str:
    return _env("KV_REST_API_TOKEN", "UPSTASH_REDIS_REST_TOKEN")


def enabled() -> bool:
    return bool(_url() and _token())


def _run(*command: str) -> Any:
    if not enabled():
        raise StoreError(503, "the shared list is not set up")
    try:
        r = httpx.post(_url(), headers={"Authorization": f"Bearer {_token()}"}, json=list(command), timeout=15)
        r.raise_for_status()
        return r.json()["result"]
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise StoreError(502, "the database did not answer") from exc


def entries() -> List[Dict[str, Any]]:
    flat = _run("HGETALL", KEY) or []
    out = []
    for raw in flat[1::2]:
        try:
            out.append(json.loads(raw))
        except ValueError:
            continue
    return sorted(out, key=lambda e: e.get("at", 0), reverse=True)


def _text(value: Any, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _num(value: Any) -> Any:
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return value if ok else None


def _clean(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Keep only the fields the page reads, each with the type it expects."""
    score = entry.get("score")
    saved = entry.get("saved")
    keys = ("title", "turns", "note", "noteRaw", "patient", "source", "timings", "cost", "attested", "duration_s")
    return {
        "title": _text(entry.get("title"), 80) or "Consultation",
        "source": _text(entry.get("source"), 40) or "pasted transcript",
        **{k: int(_num(entry.get(k)) or 0) for k in ("turns", "ok", "check", "conflict")},
        **{k: _num(entry.get(k)) for k in ("asr_s", "llm_s", "inr")},
        "score": {k: int(_num(score.get(k)) or 0) for k in ("found", "expected")} if isinstance(score, dict) else None,
        "saved": {k: saved[k] for k in keys if k in saved} if isinstance(saved, dict) else None,
    }


def add(entry: Dict[str, Any]) -> Dict[str, Any]:
    entry = {**_clean(entry), "id": uuid.uuid4().hex, "at": int(time.time() * 1000)}
    raw = json.dumps(entry, ensure_ascii=False)
    if len(raw.encode()) > MAX_BYTES:
        raise StoreError(413, "that consultation is too long to store")
    _run("HSET", KEY, entry["id"], raw)
    for old in entries()[KEEP:]:
        _run("HDEL", KEY, old["id"])
    return entry


def delete(entry_id: str) -> None:
    _run("HDEL", KEY, entry_id)


def clear() -> None:
    _run("DEL", KEY)
