"""Demo original: your Triada module decides whether four residues are consistent."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hybrid" / "triada"))
from rns import RNS  # noqa: E402

rns = RNS(4)
residues = json.load(sys.stdin)
ok = rns.consistent(residues)
print(json.dumps({"ok": ok, "value": rns.from_rns(residues) if ok else None}))
