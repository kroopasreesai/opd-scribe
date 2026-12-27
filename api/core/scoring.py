"""Term-matching score of a reviewed note against a gold note. Used by the app and eval/run_eval.py."""
from __future__ import annotations

WORDS = {
    "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
    "fifteen": "15", "twenty": "20", "thirty": "30", "ek": "1", "do": "2", "teen": "3",
    "char": "4", "paanch": "5", "panch": "5", "chhe": "6", "che": "6", "saat": "7",
    "aath": "8", "nau": "9", "das": "10", "hafte": "weeks", "hafte": "weeks",
}


def tokens(text: str):
    out = []
    for raw in str(text).lower().replace("-", " ").replace("/", " ").split():
        word = "".join(ch for ch in raw if ch.isalnum() or ch == ".")
        if not word:
            continue
        word = WORDS.get(word, word)
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        out.append(word)
    return out


def norm(text: str) -> str:
    return " ".join(tokens(text))


def section_text(note: dict, key: str) -> str:
    for sec in note.get("sections", []):
        if sec.get("key") == key:
            parts = []
            for item in sec["items"]:
                parts.append(" ".join(str(v) for v in item.values() if isinstance(v, str)))
            return norm(" ".join(parts))
    return ""


def all_text(note: dict) -> str:
    return norm(
        " ".join(
            " ".join(str(v) for v in item.values() if isinstance(v, str))
            for sec in note.get("sections", [])
            for item in sec["items"]
        )
    )


def has(term: str, text: str) -> bool:
    want = tokens(term)
    have = set(tokens(text))
    return bool(want) and all(w in have for w in want)


def score(note: dict, gold: dict) -> dict:
    checks = []
    every = all_text(note)

    for term in gold.get("complaint", []):
        checks.append((f"complaint:{term}", has(term, every)))
    if gold.get("duration"):
        checks.append((f"duration:{gold['duration']}", has(gold["duration"], every)))
    for key, section in (("past_medical", "past_medical"), ("current_medication", "current_medications"), ("allergy", "allergies")):
        for term in gold.get(key, []):
            checks.append((f"{key}:{term}", has(term, section_text(note, section)) or has(term, every)))
    for term in gold.get("vitals", []):
        checks.append((f"vital:{term}", has(term, section_text(note, "vitals")) or has(term, every)))
    for term in gold.get("diagnosis", []):
        checks.append((f"dx:{term}", has(term, section_text(note, "diagnosis")) or has(term, every)))
    for term in gold.get("investigations", []):
        checks.append((f"inv:{term}", has(term, section_text(note, "investigations")) or has(term, every)))
    for term in gold.get("follow_up", []):
        checks.append((f"fu:{term}", has(term, section_text(note, "follow_up")) or has(term, every)))
    rx = section_text(note, "prescription")
    for med in gold.get("prescription", []):
        ok = has(med["drug"], rx)
        if ok and med.get("strength"):
            ok = has(med["strength"], rx)
        if ok and med.get("frequency"):
            ok = has(med["frequency"].split()[0], rx)
        if ok and med.get("duration"):
            ok = has(med["duration"], rx)
        checks.append((f"rx:{med['drug']}", ok))

    found = sum(1 for _, ok in checks if ok)
    return {
        "expected": len(checks),
        "found": found,
        "missed": [name for name, ok in checks if not ok],
    }
