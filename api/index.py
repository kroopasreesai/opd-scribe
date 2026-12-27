"""OPD Scribe: a doctor-scribe prototype for a busy Indian OPD.

This is the deployment entry point: one ASGI app. The browser holds the
consultation and the server transforms it. The only thing stored is the shared
list of attested consultations (see core/store.py).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

HERE = Path(__file__).resolve().parent
CORE = HERE / "core"
PUBLIC = HERE.parent / "public"
sys.path.insert(0, str(CORE))

import pipeline  # noqa: E402
import store  # noqa: E402
from data_bundle import CONSULTS, EVAL  # noqa: E402
from schema import Note  # noqa: E402
from scoring import score  # noqa: E402

WORK_DIR = Path(os.environ.get("WORK_DIR", "/tmp/opd-scribe"))
try:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    WORK_DIR = Path("/tmp")

app = FastAPI(title="OPD Scribe", docs_url=None, redoc_url=None)

BY_ID = {c["id"]: c for c in CONSULTS}


def consults() -> List[Dict[str, Any]]:
    return [
        {
            "id": c["id"],
            "title": c.get("title", c["id"]),
            "blurb": c.get("blurb", ""),
            "turns": len(c.get("turns", [])),
            "has_audio": False,
            "audio_url": None,
        }
        for c in CONSULTS
    ]


def load_consult(cid: str) -> Dict[str, Any]:
    if cid not in BY_ID:
        raise HTTPException(404, "no such consultation")
    return BY_ID[cid]


def _turns(raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    turns: List[Dict[str, Any]] = []
    for t in raw:
        text = (t.get("text") or "").strip()
        if not text:
            continue
        turns.append(
            {
                "id": len(turns) + 1,
                "start": float(t.get("start") or 0.0),
                "end": float(t.get("end") or 0.0),
                "speaker": (t.get("speaker") or "unknown").lower(),
                "text": text,
            }
        )
    return turns


@app.post("/api/index")
async def dispatch(request: Request):
    """One endpoint for the deployed app: the operation travels in the body.

    Serverless platforms route a function by its file path, so a single
    dispatcher keeps the whole API behind one URL without rewrites.
    """
    ctype = request.headers.get("content-type", "")
    if "multipart/form-data" in ctype:
        form = await request.form()
        if form.get("op") == "transcribe" and form.get("file") is not None:
            return await transcribe(form["file"])  # type: ignore[arg-type]
        raise HTTPException(400, "unknown operation")
    try:
        body = await request.json()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, "expected JSON") from exc
    op = body.get("op")
    if op == "health":
        return health()
    if op == "config":
        return config()
    if op == "eval":
        return eval_results()
    if op == "demo":
        return demo(str(body.get("id", "")))
    if op == "demo_audio":
        return demo_audio(str(body.get("id", "")))
    if op == "paste":
        return paste(TranscriptIn(text=str(body.get("text", ""))))
    if op == "note":
        payload = {k: v for k, v in body.items() if k != "op"}
        return note(NoteIn(**payload))
    if op == "score":
        return score(body.get("note") or {}, body.get("gold") or {})
    if op in ("sessions", "save_session", "delete_session", "clear_sessions"):
        return shared(op, body)
    if op == "fhir":
        payload = {k: v for k, v in body.items() if k != "op"}
        return fhir(FhirIn(**payload))
    raise HTTPException(400, f"unknown operation: {op}")


def shared(op: str, body: Dict[str, Any]) -> Dict[str, Any]:
    try:
        if op == "sessions":
            on = store.enabled()
            return {"enabled": on, "sessions": store.entries() if on else []}
        if op == "save_session":
            entry = body.get("entry")
            if not isinstance(entry, dict):
                raise HTTPException(400, "nothing to store")
            return {"entry": store.add(entry)}
        if op == "delete_session":
            store.delete(str(body.get("id") or ""))
        else:
            store.clear()
        return {"ok": True}
    except store.StoreError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "asr": pipeline.ASR_MODEL, "llm": pipeline.LLM_MODEL, "key": bool(pipeline.GROQ_KEY)}


@app.get("/api/config")
def config() -> Dict[str, Any]:
    return {
        "consults": consults(),
        "asr_model": pipeline.ASR_MODEL,
        "llm_model": pipeline.LLM_MODEL,
        "asr_price_usd_per_hour": pipeline.ASR_USD_PER_HOUR,
        "doctor": {
            "name": os.environ.get("DOCTOR_NAME", "Dr. A. Rao"),
            "reg_no": os.environ.get("DOCTOR_REG_NO", "KMC 000000"),
        },
    }


@app.post("/api/demo/{cid}")
def demo(cid: str) -> Dict[str, Any]:
    data = load_consult(cid)
    return {
        "turns": _turns(data.get("turns", [])),
        "patient": data.get("patient", {}),
        "title": data.get("title", cid),
        "source": "scripted transcript",
        "duration_s": None,
    }


@app.post("/api/demo/{cid}/audio")
def demo_audio(cid: str) -> Dict[str, Any]:
    raise HTTPException(404, "this deployment has no recordings; record with the microphone instead")


@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...)) -> Dict[str, Any]:
    ext = os.path.splitext(file.filename or "audio.webm")[1] or ".webm"
    path = WORK_DIR / f"{uuid.uuid4().hex[:12]}{ext}"
    with open(path, "wb") as fh:
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
    size = os.path.getsize(path)
    if size < 2000:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise HTTPException(400, "that recording is too short to transcribe")
    try:
        result = pipeline.transcribe(str(path))
    except pipeline.PipelineError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    turns, role_s = pipeline.attribute_roles(_turns(result["turns"]))
    return {
        "turns": turns,
        "patient": {"name": "Demo patient"},
        "title": "Recorded consultation",
        "source": "live microphone",
        "duration_s": result["duration_s"],
        "asr_s": result["asr_s"],
        "role_s": round(role_s, 2),
        "language": result.get("language", ""),
        "bytes": size,
    }


class TranscriptIn(BaseModel):
    text: str


@app.post("/api/paste")
def paste(body: TranscriptIn) -> Dict[str, Any]:
    raw = []
    for line in body.text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^(doctor|dr\.?|patient|pt\.?|attendant|att\.?)\s*[:\-]\s*(.*)$", line, re.I)
        if m:
            who = m.group(1).lower()
            speaker = "doctor" if who.startswith("d") else ("patient" if who.startswith("p") else "attendant")
            raw.append({"speaker": speaker, "text": m.group(2)})
        else:
            raw.append({"speaker": "unknown", "text": line})
    if not raw:
        raise HTTPException(400, "nothing to read")
    return {
        "turns": _turns(raw),
        "patient": {"name": "Demo patient"},
        "title": "Pasted transcript",
        "source": "pasted transcript",
        "duration_s": None,
    }


class NoteIn(BaseModel):
    turns: List[Dict[str, Any]]
    patient: Dict[str, Any] = Field(default_factory=dict)
    title: str = "Consultation"
    source: str = ""
    duration_s: Optional[float] = None
    asr_s: Optional[float] = None
    role_s: Optional[float] = None
    doctor: Optional[Dict[str, str]] = None


@app.post("/api/note")
def note(body: NoteIn) -> Dict[str, Any]:
    turns = _turns(body.turns)
    if not turns:
        raise HTTPException(400, "no transcript to read")
    role_s = body.role_s
    if not any(t["speaker"] != "unknown" for t in turns):
        turns, measured = pipeline.attribute_roles(turns)
        role_s = round(measured, 2)
    started = time.time()
    try:
        drafted, meta = pipeline.draft_note(turns)
    except pipeline.PipelineError as exc:
        raise HTTPException(502, str(exc)) from exc
    reviewed = pipeline.review(drafted, turns)
    cost = pipeline.estimate_cost(body.duration_s or 0.0, meta["usage"])
    return {
        "turns": turns,
        "note": reviewed,
        "note_raw": drafted.model_dump(),
        "cost": cost,
        "timings": {
            "asr_s": body.asr_s,
            "role_s": role_s,
            "llm_s": meta["llm_s"],
            "total_s": round(time.time() - started, 2),
            "audio_s": body.duration_s,
        },
        "patient": body.patient,
        "title": body.title,
        "source": body.source,
    }


class FhirIn(BaseModel):
    note_raw: Dict[str, Any]
    patient: Dict[str, str] = Field(default_factory=dict)
    doctor: Dict[str, str] = Field(default_factory=dict)


@app.post("/api/fhir")
def fhir(body: FhirIn) -> JSONResponse:
    try:
        parsed = Note.model_validate(body.note_raw)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(400, f"could not read that note: {exc}") from exc
    try:
        bundle = pipeline.fhir_bundle(parsed, body.patient, body.doctor)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": f"fhir: {type(exc).__name__}: {exc}"}, status_code=500)
    return JSONResponse(bundle, headers={"Content-Disposition": 'attachment; filename="opconsult-record.json"'})


@app.get("/api/eval")
def eval_results() -> Dict[str, Any]:
    data = dict(EVAL)
    data["available"] = bool(data.get("cases"))
    return data


# Locally the app serves the page too; on Vercel the CDN serves public/ and only /api reaches this function.
if os.environ.get("LOCAL_STATIC") == "1" and PUBLIC.exists():
    app.mount("/", StaticFiles(directory=str(PUBLIC), html=True), name="public")
