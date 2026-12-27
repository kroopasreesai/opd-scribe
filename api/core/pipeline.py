"""The scribe pipeline: audio -> turns -> note -> checks.

Everything here is deliberately boring and traceable. The model drafts; the
server decides what is supported by the transcript and what needs a doctor's
eyes.
"""
from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

import httpx

from lexicon import classes_for_allergy, lookup
from schema import NOTE_JSON_SCHEMA, ROLES_JSON_SCHEMA, Note

GROQ_BASE = os.environ.get("GROQ_BASE", "https://api.groq.com/openai/v1")
GROQ_KEY = os.environ.get("GROQ_API_KEY", "")
ASR_MODEL = os.environ.get("ASR_MODEL", "whisper-large-v3-turbo")
LLM_MODEL = os.environ.get("LLM_MODEL", "openai/gpt-oss-120b")
ROLE_MODEL = os.environ.get("ROLE_MODEL", "openai/gpt-oss-20b")

# Groq list price at build time, USD per million tokens. Shown in the UI as an
# estimate, with the token counts that produced it.
PRICE_IN_PER_M = float(os.environ.get("PRICE_IN_PER_M", "0.15"))
PRICE_OUT_PER_M = float(os.environ.get("PRICE_OUT_PER_M", "0.75"))
ASR_USD_PER_HOUR = 0.04
USD_INR = 88.0


class PipelineError(RuntimeError):
    pass


def _headers() -> Dict[str, str]:
    if not GROQ_KEY:
        raise PipelineError("GROQ_API_KEY is not set")
    return {"Authorization": f"Bearer {GROQ_KEY}"}


def _chat(messages: List[Dict[str, str]], schema: Dict[str, Any], name: str, model: Optional[str] = None) -> Tuple[Dict[str, Any], Dict[str, int], float]:
    """One strict-JSON chat call, with backoff for the free tier's token rate limit."""
    payload = {
        "model": model or LLM_MODEL,
        "messages": messages,
        "temperature": 0,
        "max_completion_tokens": 4096,
        "reasoning_effort": os.environ.get("REASONING_EFFORT", "medium"),
        "response_format": {"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}},
    }
    started = time.time()
    last_err = ""
    for attempt in range(4):
        try:
            with httpx.Client(timeout=120) as client:
                r = client.post(f"{GROQ_BASE}/chat/completions", headers=_headers(), json=payload)
            if r.status_code == 429:
                wait = 12.0
                m = re.search(r"try again in ([\d.]+)s", r.text)
                if m:
                    wait = float(m.group(1)) + 1.5
                last_err = "rate limited"
                time.sleep(min(wait, 30))
                continue
            if r.status_code != 200:
                last_err = f"{r.status_code}: {r.text[:300]}"
                time.sleep(1.5)
                continue
            body = r.json()
            content = body["choices"][0]["message"]["content"]
            return json.loads(content), body.get("usage", {}), time.time() - started
        except Exception as exc:  # noqa: BLE001 - surfaced as PipelineError below
            last_err = str(exc)
            time.sleep(1.5)
    raise PipelineError(f"model call failed ({name}): {last_err}")


def transcribe(path: str, language: Optional[str] = None) -> Dict[str, Any]:
    """Transcribe an audio file with Whisper on Groq. Returns turns."""
    started = time.time()
    data = {"model": ASR_MODEL, "response_format": "verbose_json", "temperature": "0"}
    if language:
        data["language"] = language
    with open(path, "rb") as fh:
        files = {"file": (os.path.basename(path), fh, "application/octet-stream")}
        with httpx.Client(timeout=180) as client:
            r = client.post(f"{GROQ_BASE}/audio/transcriptions", headers=_headers(), files=files, data=data)
    if r.status_code != 200:
        raise PipelineError(f"transcription failed: {r.status_code} {r.text[:300]}")
    body = r.json()
    segments = body.get("segments") or []
    turns: List[Dict[str, Any]] = []
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        turns.append(
            {
                "start": round(float(seg.get("start", 0.0)), 2),
                "end": round(float(seg.get("end", 0.0)), 2),
                "text": text,
                "speaker": "unknown",
            }
        )
    if not turns and body.get("text"):
        turns = [{"start": 0.0, "end": 0.0, "text": body["text"].strip(), "speaker": "unknown"}]
    for i, turn in enumerate(turns, start=1):
        turn["id"] = i
    return {
        "turns": turns,
        "language": body.get("language", ""),
        "duration_s": round(float(body.get("duration", 0.0)), 1),
        "asr_s": round(time.time() - started, 2),
        "model": ASR_MODEL,
    }


ROLE_SYSTEM = (
    "You label who is speaking in a transcript of an Indian outpatient consultation. "
    "The doctor asks questions, examines and prescribes. The patient reports symptoms and answers. "
    "An attendant is a family member who answers for the patient. "
    "Label every turn you are given, using its bracketed number."
)

NOTE_SYSTEM = """You are the scribe behind an outpatient (OPD) note in India.
You read a transcript of a consultation spoken in Hinglish (Hindi and English mixed) and write the clinical note in English.

Rules you must not break:
1. Write every field in English. Translate what the patient said; never copy Hindi words into the note. Drug names and numbers stay as spoken.
2. Record only what was said. If something was not discussed, leave that list empty. Never invent a value, a dose, a duration, an allergy, a vital sign or a diagnosis.
3. Every item must carry "turns": the bracketed transcript turn numbers that support it. Use only numbers that exist in the transcript. If you cannot point to a turn, do not write the item.
4. Every medicine the doctor names with a dose or a frequency is a row in "prescription", even inside a long sentence. Keep the drug name exactly as spoken ("Dolo 650"), put the strength in "strength" ("650 mg"), the frequency in plain English ("three times a day after food"), the duration as spoken ("3 days"). If the doctor later withdraws or replaces a medicine in the same consultation, leave the withdrawn one out of "prescription" and list only what the doctor finally prescribes. A patient's objection alone does not withdraw it.
5. A medicine the patient says they already take goes in "current_medications", not in "prescription".
6. Vitals only when the doctor read them out: one item per reading, in "text", exactly as said ("Temperature 101.2", "BP 138/86", "Pulse 98", "SpO2 97"). Never add a unit, a degree sign or a scale that was not said.
7. If the patient says they have no allergy, "allergies" is empty. Do not record the denial as an allergy.
8. Diagnosis only when the doctor states one. One short line per item. No narrative, no advice that was not given.
9. The note is a draft for a doctor to check. Never phrase anything as confirmed.

Example of the shape I want, for the turn "[4] PATIENT: teen din se bukhar hai, Dolo 650 din mein teen baar le raha hoon":
{"chief_complaints":[{"text":"Fever for three days","turns":[4]}],
 "current_medications":[{"drug":"Dolo 650","strength":"650 mg","route":"","frequency":"three times a day","duration":"","instruction":"","turns":[4]}],
 "prescription":[], "history":[], "past_medical":[], "allergies":[], "family_history":[], "social_history":[],
 "vitals":[], "examination":[], "diagnosis":[], "investigations":[], "advice":[], "follow_up":[], "red_flags":[]}
"""


def attribute_roles(turns: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], float]:
    lines = [f"[{t['id']}] {t['text']}" for t in turns]
    messages = [
        {"role": "system", "content": ROLE_SYSTEM},
        {"role": "user", "content": "Transcript turns:\n" + "\n".join(lines)},
    ]
    try:
        obj, _, secs = _chat(messages, ROLES_JSON_SCHEMA, "roles", model=ROLE_MODEL)
        by_id = {int(r["turn"]): r["speaker"] for r in obj.get("roles", []) if str(r.get("turn", "")).isdigit()}
        for t in turns:
            if t["id"] in by_id:
                t["speaker"] = by_id[t["id"]]
    except PipelineError:
        secs = 0.0
    return turns, secs


def _transcript_block(turns: List[Dict[str, Any]]) -> str:
    return "\n".join(f"[{t['id']}] {t.get('speaker', 'unknown').upper()}: {t['text']}" for t in turns)


def draft_note(turns: List[Dict[str, Any]]) -> Tuple[Note, Dict[str, Any]]:
    messages = [
        {"role": "system", "content": NOTE_SYSTEM},
        {"role": "user", "content": "Consultation transcript:\n" + _transcript_block(turns)},
    ]
    obj, usage, secs = _chat(messages, NOTE_JSON_SCHEMA, "opd_note")
    note = Note.model_validate(obj)
    return note, {"usage": usage, "llm_s": round(secs, 2), "model": LLM_MODEL}


NUM_RE = re.compile(r"\d+(?:\.\d+)?")

# numbers the transcript may say as words; "teen din" must satisfy "3 days"
WORD_NUMBERS = {
    "ek": "1", "one": "1", "do": "2", "two": "2", "teen": "3", "three": "3",
    "char": "4", "four": "4", "paanch": "5", "panch": "5", "five": "5",
    "chhe": "6", "che": "6", "six": "6", "saat": "7", "seven": "7",
    "aath": "8", "eight": "8", "nau": "9", "nine": "9", "das": "10", "ten": "10",
    "gyarah": "11", "barah": "12", "pandrah": "15", "bees": "20", "tees": "30",
    "sau": "100", "hundred": "100",
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9. ]+", " ", text.lower()).strip()


def _numbers(text: str) -> List[str]:
    return NUM_RE.findall(text)


def _item_text(fields: Dict[str, Any]) -> str:
    keys = ["text", "name", "value", "drug", "strength", "frequency", "duration", "instruction", "route", "unit"]
    return " ".join(str(fields.get(k) or "") for k in keys).strip()

_BP_RE = re.compile(r"(?<![\d/])(\d{2,3})\s*/\s*(\d{2,3})(?![\d/])")
_TEMP_WORD_RE = re.compile(r"(?i)\b(?:temperature|temp|fever)\b[^.\n]{0,24}?(\d{2,3}(?:\.\d)?)")
_TEMP_DEG_RE = re.compile(r"(?i)(\d{2,3}(?:\.\d)?)\s*(?:\u00b0|degrees?\b|deg\b)")
_NO_ALLERGY_RE = re.compile(
    r"(?i)(no\s+(?:known\s+)?allerg\w*|not\s+allergic|allergic\s+(?:nahi|nahin|nhi)"
    r"|allerg\w*\s+(?:nahi|nahin|nhi|na)\b|koi\s+allerg\w*\s+(?:nahi|nahin|nhi|na)\b)"
)


def _vital_mentions(text: str) -> List[Tuple[str, str]]:
    """A pressure or a temperature said out loud while telling the story."""
    found: List[Tuple[str, str]] = []
    for m in _BP_RE.finditer(text):
        found.append(("BP", f"{m.group(1)}/{m.group(2)}"))
    for m in list(_TEMP_WORD_RE.finditer(text)) + list(_TEMP_DEG_RE.finditer(text)):
        raw = m.group(1)
        try:
            value = float(raw)
        except ValueError:
            continue
        if 95.0 <= value <= 110.0:
            found.append(("Temperature", raw))
    seen: List[Tuple[str, str]] = []
    for pair in found:
        if pair not in seen:
            seen.append(pair)
    return seen


def review(note: Note, turns: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Attach the quoted evidence, then decide what a doctor must look at."""
    by_id = {t["id"]: t for t in turns}

    allergy_text = " ; ".join(i.text for i in note.allergies)
    allergy_classes = classes_for_allergy(allergy_text)
    allergy_classes += classes_for_allergy(" ; ".join(m.drug for m in note.current_medications))
    allergy_classes = sorted(set(allergy_classes))

    sections: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {"ok": 0, "check": 0, "conflict": 0}

    def render_item(fields: Dict[str, Any], turns_used: List[int]) -> Dict[str, Any]:
        evidence = []
        used_text = ""
        for tid in turns_used:
            t = by_id.get(int(tid)) if str(tid).isdigit() else None
            if t:
                evidence.append(
                    {"turn": t["id"], "speaker": t.get("speaker", "unknown"), "text": t["text"], "start": t.get("start")}
                )
                used_text += " " + t["text"]
        flags: List[str] = []
        status = "ok"
        if not evidence:
            status = "check"
            flags.append("no transcript turn supports this line")
        else:
            spoken = set(_numbers(used_text))
            spoken_words = {w for w in _norm(used_text).split() if w in WORD_NUMBERS}
            spoken_digits = spoken | {WORD_NUMBERS[w] for w in spoken_words}
            for num in _numbers(_item_text(fields)):
                if num not in spoken_digits and _norm(num) not in _norm(used_text):
                    status = "check"
                    flags.append(f'"{num}" does not appear in the transcript')
            lowered = _norm(used_text)
            if ("\u00b0f" in fields.get("text", "").lower() or "fahrenheit" in fields.get("text", "").lower()) and not any(
                u in lowered for u in ("f", "fahrenheit", "degree")
            ):
                status = "check"
                flags.append("temperature scale not stated in the transcript")
        item = dict(fields)
        item["evidence"] = evidence
        item["status"] = status
        item["flags"] = sorted(set(flags))
        return item

    def add(key: str, label: str, items: List[Dict[str, Any]]) -> None:
        if items:
            sections.append({"key": key, "label": label, "items": items})

    add("chief_complaints", "Chief complaint", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.chief_complaints])
    add("history", "History of present illness", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.history])
    add("past_medical", "Past medical history", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.past_medical])
    add("current_medications", "Current medicines", [render_item(m.model_dump(exclude={"turns"}), m.turns) for m in note.current_medications])
    allergy_items = [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.allergies]
    if not allergy_items:
        # An empty section reads as "never asked". If the transcript records the
        # denial, say so, and keep the turn behind it.
        for t in turns:
            if _NO_ALLERGY_RE.search(t.get("text", "") or ""):
                allergy_items = [
                    {
                        "text": "No known allergies (as stated)",
                        "evidence": [
                            {
                                "turn": t["id"],
                                "speaker": t.get("speaker", "unknown"),
                                "text": t["text"],
                                "start": t.get("start"),
                            }
                        ],
                        "status": "ok",
                        "flags": [],
                    }
                ]
                break
    add("allergies", "Allergies", allergy_items)
    add("family_history", "Family history", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.family_history])
    add("social_history", "Social history", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.social_history])
    vital_items = [render_item(v.model_dump(exclude={"turns"}), v.turns) for v in note.vitals]
    already = set()
    for v in vital_items:
        already.update(_numbers(_item_text(v)))
    def _covered(label: str, value: str) -> bool:
        parts = [p for p in value.split("/") if p]
        if not parts:
            return False
        if label == "Temperature":
            # 100 and 100.4 are the same reading said two ways.
            try:
                v = float(value)
            except ValueError:
                return all(p in already for p in parts)
            for other in already:
                try:
                    if abs(float(other) - v) <= 0.6:
                        return True
                except ValueError:
                    continue
            return False
        return all(p in already for p in parts)

    def _has(kind: str) -> bool:
        for v in vital_items:
            low = _item_text(v).lower()
            if kind == "temp" and ("temp" in low or "fever" in low):
                return True
            if kind == "bp" and ("/" in low or " by " in low or "bp" in low):
                return True
        return False

    promoted = 0
    for prose in list(note.history) + list(note.chief_complaints) + list(note.examination):
        for label, value in _vital_mentions(_item_text(prose.model_dump(exclude={"turns"}))):
            # Only fill a gap. If vitals already carries a reading of that kind,
            # a second number from the story is the doctor's to reconcile.
            if label == "Temperature" and _has("temp"):
                continue
            if label == "BP" and _has("bp"):
                continue
            parts = [p for p in value.split("/") if p]
            if _covered(label, value):
                continue
            if promoted >= 3:
                break
            evidence = []
            for tid in prose.turns:
                t = by_id.get(int(tid)) if str(tid).isdigit() else None
                if t:
                    evidence.append(
                        {"turn": t["id"], "speaker": t.get("speaker", "unknown"), "text": t["text"], "start": t.get("start")}
                    )
            if not evidence:
                continue
            vital_items.append(
                {
                    "text": f"{label} {value} (as stated)",
                    "evidence": evidence,
                    "status": "check",
                    "flags": ["stated while describing the illness, not read out as a vital - confirm it"],
                }
            )
            already.update(parts)
            promoted += 1
    # A temperature spoken while telling the story ("kal raat 101 tha") is often
    # carried in prose without the word temperature next to the number. If the
    # transcript says fever and a plausible reading in the same turn, surface it.
    has_temp = any("temp" in _item_text(v).lower() or "fever" in _item_text(v).lower() for v in vital_items)
    if not has_temp:
        for t in turns:
            text = t.get("text", "") or ""
            if not re.search(r"(?i)(bukhar|fever|temperature|temp)", text):
                continue
            for raw in re.findall(r"(?<![\d.])(\d{2,3}(?:\.\d)?)(?![\d.])", text):
                try:
                    value = float(raw)
                except ValueError:
                    continue
                if not (95.0 <= value <= 110.0):
                    continue
                if raw in already:
                    continue
                vital_items.append(
                    {
                        "text": f"Temperature {raw} (as stated)",
                        "evidence": [
                            {"turn": t["id"], "speaker": t.get("speaker", "unknown"), "text": text, "start": t.get("start")}
                        ],
                        "status": "check",
                        "flags": ["said while describing the illness, not read out as a vital - confirm it"],
                    }
                )
                already.add(raw)
                break
            else:
                continue
            break
    add("vitals", "Vitals", vital_items)
    add("examination", "Examination", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.examination])
    add("diagnosis", "Provisional diagnosis", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.diagnosis])
    add("investigations", "Investigations", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.investigations])

    rx_items = []
    for med in note.prescription:
        item = render_item(med.model_dump(exclude={"turns"}), med.turns)
        hit = lookup(med.drug) if med.drug else None
        if med.drug and not hit:
            if item["status"] == "ok":
                item["status"] = "check"
            item["flags"].append("drug name not in the local lexicon, check it")
        if hit:
            item["generic"] = hit[0]
            item["drug_class"] = hit[1]
            if hit[1] in allergy_classes:
                item["status"] = "conflict"
                item["withheld"] = True
                item["flags"].append(f"recorded allergy covers this class ({hit[1]})")
            elif allergy_classes and hit[1] in ("cephalosporin",) and "penicillin" in allergy_classes:
                if item["status"] == "ok":
                    item["status"] = "check"
                item["flags"].append("related antibiotic class, check cross-reactivity")
        rx_items.append(item)
    add("prescription", "Prescription", rx_items)

    add("advice", "Advice", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.advice])
    add("follow_up", "Follow-up", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.follow_up])
    add("red_flags", "Red flags given", [render_item(i.model_dump(exclude={"turns"}), i.turns) for i in note.red_flags])

    tray = []
    for sec in sections:
        for item in sec["items"]:
            counts[item["status"]] = counts.get(item["status"], 0) + 1
            if item["status"] != "ok":
                tray.append({"section": sec["label"], **item})

    return {
        "sections": sections,
        "tray": tray,
        "counts": counts,
        "allergy_classes": allergy_classes,
        "can_attest": counts.get("conflict", 0) == 0,
    }


def estimate_cost(asr_seconds: float, usage: Dict[str, int]) -> Dict[str, Any]:
    asr_usd = (asr_seconds / 3600.0) * ASR_USD_PER_HOUR
    tin = int(usage.get("prompt_tokens", 0) or 0)
    tout = int(usage.get("completion_tokens", 0) or 0)
    llm_usd = tin / 1e6 * PRICE_IN_PER_M + tout / 1e6 * PRICE_OUT_PER_M
    total = asr_usd + llm_usd
    return {
        "asr_usd": round(asr_usd, 6),
        "llm_usd": round(llm_usd, 6),
        "usd": round(total, 6),
        "inr": round(total * USD_INR, 3),
        "tokens_in": tin,
        "tokens_out": tout,
    }


def fhir_bundle(note: Note, patient: Dict[str, str], doctor: Dict[str, str]) -> Dict[str, Any]:
    """A Composition shaped after ABDM's OPConsultRecord profile."""

    def section(title: str, lines: List[str]) -> Dict[str, Any]:
        return {
            "title": title,
            "text": {"status": "generated", "div": "<div>" + "".join(f"<p>{ln}</p>" for ln in lines) + "</div>"},
        }

    secs = []
    groups = (
        (note.chief_complaints, "Chief complaints", lambda i: i.text),
        (note.history, "History", lambda i: i.text),
        (note.past_medical, "Past medical history", lambda i: i.text),
        (note.current_medications, "Current medications", lambda m: f"{m.drug} {m.strength} {m.frequency}".strip()),
        (note.allergies, "Allergies", lambda i: i.text),
        (note.vitals, "Vitals", lambda v: v.text),
        (note.examination, "Examination", lambda i: i.text),
        (note.diagnosis, "Diagnosis", lambda i: i.text),
        (note.investigations, "Investigations", lambda i: i.text),
        (note.prescription, "Medication request", lambda m: f"{m.drug} {m.strength} {m.frequency} {m.duration}".strip()),
        (note.advice, "Advice", lambda i: i.text),
        (note.follow_up, "Follow up", lambda i: i.text),
    )
    for items, title, fmt in groups:
        if items:
            secs.append(section(title, [fmt(i) for i in items]))

    return {
        "resourceType": "Composition",
        "meta": {"profile": ["https://nrces.in/ndhm/fhir/r4/StructureDefinition/OPConsultRecord"]},
        "status": "preliminary",
        "type": {
            "coding": [
                {
                    "system": "http://snomed.info/sct",
                    "code": "371530004",
                    "display": "Clinical consultation report",
                }
            ],
            "text": "OP consultation record",
        },
        "subject": {"display": patient.get("name", "Synthetic patient"), "reference": "Patient/demo"},
        "date": time.strftime("%Y-%m-%dT%H:%M:%S+05:30"),
        "author": [{"display": doctor.get("name", "Treating doctor")}],
        "custodian": {"display": "OPD Scribe (demo)"},
        "section": secs,
        "note": [
            {
                "text": "Draft generated by a scribe and attested by the treating doctor. Demo data is synthetic. "
                "Shaped after the ABDM OPConsultRecord profile, not validated against it."
            }
        ],
    }
