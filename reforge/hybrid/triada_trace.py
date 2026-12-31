"""Read-only score audit for VEER. All inputs are recorded integers."""

import argparse
import json
import sys
from pathlib import Path

from triada.rns import RNS

RNS4 = RNS(4)


def analyze(a, b, word, *, limit, used=None):
    """Check a recorded add against both the redundant channel and input operands."""
    if (
        any(type(x) is not int or x < 0 for x in (a, b, limit))
        or not a + b <= limit < RNS4.M
    ):
        raise ValueError("Require 0 <= a, b and a+b <= limit < 4080")
    if used is not None and (type(used) is not int or not 0 <= used < RNS4.M):
        raise ValueError("Invalid recorded result")
    if not isinstance(word, (list, tuple)) or len(word) not in (3, 4):
        raise ValueError(
            "Expected 3 information residues and an optional check residue"
        )
    if any(type(x) is not int or not 0 <= x < m for x, m in zip(word, RNS4.moduli)):
        raise ValueError("Noncanonical residue")
    prior = RNS4.add(RNS4.to_rns(a), RNS4.to_rns(b))
    decoded = RNS4.from_rns(word)
    different = [m for m, x, y in zip(RNS4.moduli, word, prior) if x != y]
    return {
        "expected": a + b,
        "decoded": decoded,
        "range_ok": decoded <= limit,
        "consistent": RNS4.consistent(word) if len(word) == 4 else None,
        "mismatched_moduli": different,
        "matches_operands": not different,
        "used": used,
        "used_ok": None if used is None else used == a + b,
    }


def from_event(event):
    """Read an Accumulator.event or a full /case JSON export, without trusting expected."""
    if "trial" in event:
        event = event["trial"]["event"]
    a, b = event["operands"]
    return analyze(a, b, event["after"], limit=event["limit"], used=event.get("used"))


def audit_row(line):
    fields = line.strip().split(",")
    if len(fields) != 8 or any(
        not x.isascii() or not x.isdecimal() for x in fields[:6]
    ):
        raise ValueError("Expected a,b,limit,r15,r16,r17,r31,used")

    def optional(x):
        if x == "-":
            return None
        if not x.isascii() or not x.isdecimal():
            raise ValueError("Expected an unsigned decimal or '-'")
        return int(x)

    a, b, limit, *word = map(int, fields[:6])
    check, used = map(optional, fields[6:])
    if check is not None:
        word.append(check)
    return analyze(a, b, word, limit=limit, used=used)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source", nargs="?", help="VEER JSON, or '-' for headerless audit CSV"
    )
    args = parser.parse_args()
    if args.source == "-":
        for i, line in enumerate(sys.stdin, 1):
            try:
                print(json.dumps(audit_row(line)))
            except ValueError as exc:
                raise ValueError(f"line {i}: {exc}") from exc
    else:
        paths = (
            [Path(args.source)]
            if args.source
            else [
                Path(__file__).parent / "examples" / f"{m}.json"
                for m in ("range", "triada")
            ]
        )
        for path in paths:
            print(
                json.dumps(from_event(json.loads(path.read_text(encoding="utf-8-sig"))))
            )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(f"Input error: {exc}")
