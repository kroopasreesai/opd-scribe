"""Clinical note schema, plus the JSON schema we hand to the model.

Every item carries `turns`: the transcript turn numbers that support it. The
server, not the model, attaches the quoted text, so a quote can never be
invented.
"""
from __future__ import annotations

from typing import Any, Dict, List

from pydantic import BaseModel, Field


class Item(BaseModel):
    text: str = ""
    turns: List[int] = Field(default_factory=list)


class Vital(BaseModel):
    name: str = ""
    value: str = ""
    unit: str = ""
    turns: List[int] = Field(default_factory=list)


class Med(BaseModel):
    drug: str = ""
    strength: str = ""
    route: str = ""
    frequency: str = ""
    duration: str = ""
    instruction: str = ""
    turns: List[int] = Field(default_factory=list)


class Note(BaseModel):
    chief_complaints: List[Item] = Field(default_factory=list)
    history: List[Item] = Field(default_factory=list)
    past_medical: List[Item] = Field(default_factory=list)
    current_medications: List[Med] = Field(default_factory=list)
    allergies: List[Item] = Field(default_factory=list)
    family_history: List[Item] = Field(default_factory=list)
    social_history: List[Item] = Field(default_factory=list)
    vitals: List[Item] = Field(default_factory=list)
    examination: List[Item] = Field(default_factory=list)
    diagnosis: List[Item] = Field(default_factory=list)
    investigations: List[Item] = Field(default_factory=list)
    prescription: List[Med] = Field(default_factory=list)
    advice: List[Item] = Field(default_factory=list)
    follow_up: List[Item] = Field(default_factory=list)
    red_flags: List[Item] = Field(default_factory=list)


def _obj(props: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": props,
        "required": list(props.keys()),
        "additionalProperties": False,
    }


_TURNS = {"type": "array", "items": {"type": "integer"}}
_TEXT = {"type": "string"}

_ITEM = _obj({"text": _TEXT, "turns": _TURNS})
_VITAL = _obj({"name": _TEXT, "value": _TEXT, "unit": _TEXT, "turns": _TURNS})
_MED = _obj(
    {
        "drug": _TEXT,
        "strength": _TEXT,
        "route": _TEXT,
        "frequency": _TEXT,
        "duration": _TEXT,
        "instruction": _TEXT,
        "turns": _TURNS,
    }
)


def _arr(item: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "array", "items": item}


NOTE_JSON_SCHEMA: Dict[str, Any] = _obj(
    {
        "chief_complaints": _arr(_ITEM),
        "history": _arr(_ITEM),
        "past_medical": _arr(_ITEM),
        "current_medications": _arr(_MED),
        "allergies": _arr(_ITEM),
        "family_history": _arr(_ITEM),
        "social_history": _arr(_ITEM),
        "vitals": _arr(_ITEM),
        "examination": _arr(_ITEM),
        "diagnosis": _arr(_ITEM),
        "investigations": _arr(_ITEM),
        "prescription": _arr(_MED),
        "advice": _arr(_ITEM),
        "follow_up": _arr(_ITEM),
        "red_flags": _arr(_ITEM),
    }
)

ROLES_JSON_SCHEMA: Dict[str, Any] = _obj(
    {
        "roles": _arr(
            _obj(
                {
                    "turn": {"type": "integer"},
                    "speaker": {"type": "string", "enum": ["doctor", "patient", "attendant"]},
                }
            )
        )
    }
)

SECTION_LABELS = [
    ("chief_complaints", "Chief complaint"),
    ("history", "History of present illness"),
    ("past_medical", "Past medical history"),
    ("current_medications", "Current medicines"),
    ("allergies", "Allergies"),
    ("family_history", "Family history"),
    ("social_history", "Social history"),
    ("vitals", "Vitals"),
    ("examination", "Examination"),
    ("diagnosis", "Provisional diagnosis"),
    ("investigations", "Investigations"),
    ("prescription", "Prescription"),
    ("advice", "Advice"),
    ("follow_up", "Follow-up"),
    ("red_flags", "Red flags given"),
]
