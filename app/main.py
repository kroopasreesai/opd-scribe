"""OPD Scribe: a doctor-scribe prototype for a busy Indian OPD.

Stateless on purpose: the browser holds the consultation, the server only
transforms it. That keeps it runnable on a free host with no database and no
session store, and it means nothing about a patient is kept after the response.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import pipeline  # noqa: E402
from schema import Note  # noqa: E402

DATA_DIR = BASE_DIR / "data"
WORK_DIR = Path(os.environ.get("WORK_DIR", "/tmp/opd-scribe"))
WORK_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="OPD Scribe", docs_url=None, redoc_url=None)


def consults() -> List[Dict[str, Any]]:
    out = []
    paths = sorted((DATA_DIR / "consults").glob("*.json"))
    paths.sort(key=lambda p: (json.loads(p.read_text()).get("order", 99), p.name))
    for path in paths:
        try:
            data = json.loads(path.read_text())
        except json.JSONDecodeError:
            continue
        audio = DATA_DIR / "audio" / (data.get("audio") or "")
        out.append(
            {
                "id": data["id"],
                "title": data.get("title", data["id"]),
                "blurb": data.get("blurb", ""),
                "turns": len(data.get("turns", [])),
                "has_audio": audio.exists(),
                "audio_url": f"/api/audio/{data['id']}" if audio.exists() else None,
            }
        )
    return out


def load_consult(cid: str) -> Dict[str, Any]:
    if not re.fullmatch(r"[a-z0-9_]+", cid or ""):
        raise HTTPException(404, "no such consultation")
    path = DATA_DIR / "consults" / f"{cid}.json"
    if not path.exists():
        raise HTTPException(404, "no such consultation")
    return json.loads(path.read_text())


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


@app.get("/api/audio/{cid}")
def audio(cid: str) -> FileResponse:
    data = load_consult(cid)
    path = DATA_DIR / "audio" / (data.get("audio") or "")
    if not path.exists():
        raise HTTPException(404, "no recording for this consultation")
    return FileResponse(path, media_type="audio/wav")


def _turns(raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    turns = []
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
    """Run the real ASR path on a consultation's recording."""
    data = load_consult(cid)
    path = DATA_DIR / "audio" / (data.get("audio") or "")
    if not path.exists():
        raise HTTPException(404, "no recording for this consultation")
    try:
        result = pipeline.transcribe(str(path))
    except pipeline.PipelineError as exc:
        raise HTTPException(502, str(exc)) from exc
    turns, role_s = pipeline.attribute_roles(_turns(result["turns"]))
    return {
        "turns": turns,
        "patient": data.get("patient", {}),
        "title": data.get("title", cid),
        "source": "audio through the recogniser",
        "duration_s": result["duration_s"],
        "asr_s": result["asr_s"],
        "role_s": round(role_s, 2),
        "language": result.get("language", ""),
    }


@app.post("/api/transcribe")
async def transcribe(file: UploadFile = File(...)) -> Dict[str, Any]:
    ext = os.path.splitext(file.filename or "audio.webm")[1] or ".webm"
    path = WORK_DIR / f"{uuid.uuid4().hex[:12]}{ext}"
    with open(path, "wb") as fh:
        shutil.copyfileobj(file.file, fh)
    size = os.path.getsize(path)
    if size < 2000:
        os.unlink(path)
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
    except Exception as exc:  # noqa: BLE001 - a malformed note is a client error
        raise HTTPException(400, f"could not read that note: {exc}") from exc
    bundle = pipeline.fhir_bundle(parsed, body.patient, body.doctor)
    return JSONResponse(bundle, headers={"Content-Disposition": 'attachment; filename="opconsult-record.json"'})


@app.get("/api/eval")
def eval_results() -> Dict[str, Any]:
    path = DATA_DIR / "eval_results.json"
    if not path.exists():
        return {"available": False}
    data = json.loads(path.read_text())
    data["available"] = True
    return data


app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(BASE_DIR / "static" / "index.html")


@app.get("/assumptions")
def assumptions():
    return RedirectResponse("/#assumptions")
