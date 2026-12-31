"""Append-only evidence ledger. Each entry hashes the previous one, so edits are visible."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def _digest(entry):
    return hashlib.sha256(json.dumps(entry, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read(path):
    path = Path(path)
    if not path.exists():
        return []
    # Not splitlines(): a text inside an entry may hold U+2028 or U+0085, which end a line there.
    return [json.loads(line) for line in path.read_text("utf-8").split("\n") if line]


def append(path, role, action, data):
    entries = read(path)
    entry = {"time": datetime.now(timezone.utc).isoformat(), "role": role, "action": action,
             "data": data, "previous": entries[-1]["hash"] if entries else ""}
    entry["hash"] = _digest(entry)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def verify(path):
    previous = ""
    for number, entry in enumerate(read(path)):
        body = {k: v for k, v in entry.items() if k != "hash"}
        if entry.get("previous") != previous or entry.get("hash") != _digest(body):
            return {"ok": False, "bad_entry": number}
        previous = entry["hash"]
    return {"ok": True, "bad_entry": None}
