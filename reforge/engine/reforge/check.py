"""Verified addition using your Triada residue module (hybrid/triada/rns.py, unchanged).

Three layers, each catching what the previous one cannot:
  range      information channels only, result within the limit
  triada     the redundant fourth channel agrees (any single wrong residue)
  recompute  compare with the source operands (consistent multi-channel changes)
"""
import importlib.util
from pathlib import Path

_path = Path(__file__).resolve().parents[2] / "hybrid" / "triada" / "rns.py"
_loader = importlib.util.spec_from_file_location("triada_rns", _path)
_module = importlib.util.module_from_spec(_loader)
_loader.loader.exec_module(_module)
RNS = _module.RNS


def verified_add(a, b, n=4, faults=None, limit=None):
    """faults maps a channel index (0..3) to the residue that replaces the true one."""
    rns = RNS(n)
    true = a + b
    if a < 0 or b < 0 or true >= rns.M:
        raise ValueError(f"operands must be >= 0 and sum < {rns.M}")
    residues = list(rns.add(rns.to_rns(a), rns.to_rns(b)))
    for channel, value in (faults or {}).items():
        if not 0 <= channel < len(residues):
            raise ValueError("no such channel")
        residues[channel] = value % rns.moduli[channel]
    seen = rns.from_rns(residues)
    limit = rns.M - 1 if limit is None else limit
    range_ok = seen <= limit
    triada_ok = rns.consistent(residues)
    recompute_ok = seen == true
    caught_by = ("range" if not range_ok else "triada" if not triada_ok
                 else "recompute" if not recompute_ok else None)
    return {"moduli": list(rns.moduli), "residues": residues, "seen": seen, "true": true,
            "range_ok": range_ok, "triada_ok": triada_ok, "recompute_ok": recompute_ok,
            "caught_by": caught_by, "accepted": true if caught_by else seen}


def exhaustive_single_faults(n=4):
    """Every legal number, every channel, every wrong residue."""
    rns = RNS(n)
    total = missed = false_alarms = 0
    for x in range(rns.M):
        good = list(rns.to_rns(x))
        false_alarms += not rns.consistent(good)
        for channel, modulus in enumerate(rns.moduli):
            for wrong in range(modulus):
                if wrong == good[channel]:
                    continue
                bad = good.copy()
                bad[channel] = wrong
                total += 1
                missed += rns.consistent(bad)
    return {"n": n, "numbers": rns.M, "faults": total, "missed": missed, "false_alarms": false_alarms}
