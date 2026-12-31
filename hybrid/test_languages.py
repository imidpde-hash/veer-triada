"""Cross-check raw audit decisions on every single-residue substitution for n=4."""

import json

from hybrid import audit_batch
from triada_trace import RNS4


def check():
    clean = changes = 0
    batch = []

    def flush():
        ref = audit_batch("python", batch)
        for name in ("cpp", "rust"):
            if audit_batch(name, batch) != ref:
                raise ArithmeticError(f"Incompatible {name} arithmetic")
        batch.clear()

    for x in range(RNS4.M):
        w = RNS4.to_rns(x)
        prefix = f"{x // 2},{x - x // 2},4079,"
        batch.append(prefix + ",".join(map(str, w)) + f",{x}")
        clean += 1
        for c, m in enumerate(RNS4.moduli):
            for d in range(1, m):
                v = list(w)
                v[c] = (v[c] + d) % m
                batch.append(prefix + ",".join(map(str, v)) + ",-")
                changes += 1
        if len(batch) > 3600:
            flush()
    if batch:
        flush()
    if clean != 4080 or changes != 306000:
        raise AssertionError("Wrong number of test vectors")
    return {
        "matched": ["python", "cpp", "rust"],
        "clean": clean,
        "single_residue_changes": changes,
    }


if __name__ == "__main__":
    print(json.dumps(check()))
