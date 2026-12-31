#!/usr/bin/env python3
"""ring_new: one JSON request on stdin -> one JSON reply on stdout.

Ones'-complement (end-around-carry) arithmetic on n-bit words, i.e. arithmetic
modulo 2^n - 1 with two zeros, plus reduction of a non-negative integer modulo
2^k - 1 (fold) or 2^k + 1 (nfold). Clean-room build from spec.json.

The request is parsed and fully validated into a frozen Request first; the
arithmetic only ever sees checked values. Any invalid input gives {"ok": false}.
Exit code is always 0 and nothing is written to stderr.
"""
import json
import sys
from dataclasses import dataclass
from typing import Callable, Optional, Tuple, Union

# Harness limits: checked only at the boundary (parse); the core has none.
MIN_WIDTH, MAX_WIDTH = 2, 64
ARG_LIMIT = 1 << 1024            # every argument must satisfy |a| < 2^1024
MAX_FOLD_WIDTH = 1024

Result = Union[int, bool]


@dataclass(frozen=True)
class Ring:
    """Word width n and the minus-zero mode of one request."""
    n: int
    canonical: bool

    @property
    def mask(self) -> int:
        """M = 2^n - 1: the all-ones word, the modulus and minus zero."""
        return (1 << self.n) - 1

    @property
    def sign(self) -> int:
        """S = 2^(n-1): the top bit."""
        return 1 << (self.n - 1)

    def word(self, a: int) -> int:
        """a' = a mod 2^n (non-negative): the low n bits of a as a bit pattern."""
        return a & self.mask

    def out(self, w: int) -> int:
        """Minus-zero rule for word results: M becomes 0 when canonical_zero is true."""
        return 0 if self.canonical and w == self.mask else w


# ---- operations (inputs already checked; w-role arguments already reduced to a') ----

def add(r: Ring, a: int, b: int) -> int:
    s = a + b
    return r.out(s - r.mask if s > r.mask else s)          # end-around carry


def sub(r: Ring, a: int, b: int) -> int:
    if a == 0 and b == r.mask:                             # plus zero minus minus zero
        return 0
    return r.out((a - b - 1) % r.mask + 1)                 # the value in 1..M congruent to a - b


def rot(r: Ring, a: int, k: int) -> int:
    s = k % r.n                                            # negative k rotates right
    return r.out(((a << s) | (a >> (r.n - s))) & r.mask)


def ctz(r: Ring, a: int) -> int:
    return r.n if a == 0 else (a & -a).bit_length() - 1


def fold_domain(r: Ring, x: int, k: int) -> bool:
    return x >= 0 and 1 <= k <= MAX_FOLD_WIDTH


@dataclass(frozen=True)
class Op:
    roles: str                          # one letter per argument: "w" word (read as a'), "i" integer
    run: Callable[..., Result]
    accepts: Callable[..., bool] = lambda r, *args: True    # op-specific domain check


OPS = {
    "norm":        Op("w",  lambda r, a: r.out(a)),
    "add":         Op("ww", add),
    "sub":         Op("ww", sub),
    "neg":         Op("w",  lambda r, a: r.out(r.mask - a)),
    "rot":         Op("wi", rot),
    "ctz":         Op("w",  ctz),
    "is_negative": Op("w",  lambda r, a: a >= r.sign),
    "encode":      Op("i",  lambda r, v: v if v >= 0 else r.mask + v,
                      accepts=lambda r, v: abs(v) < r.sign),           # -(S-1) <= v <= S-1
    "decode":      Op("w",  lambda r, a: a - r.mask if a >= r.sign else a),
    "residue":     Op("w",  lambda r, a: a % r.mask),
    "mask":        Op("",   lambda r: r.mask),
    "sign_bit":    Op("",   lambda r: r.sign),
    "fold":        Op("ii", lambda r, x, k: x % ((1 << k) - 1), accepts=fold_domain),
    "nfold":       Op("ii", lambda r, x, k: x % ((1 << k) + 1), accepts=fold_domain),
}


@dataclass(frozen=True)
class Request:
    """A fully validated request. Only parse() creates one."""
    op: Op
    ring: Ring
    args: Tuple[int, ...]

    def result(self) -> Result:
        return self.op.run(self.ring, *self.args)


def is_int(v: object) -> bool:
    """A JSON integer: Python int but not bool (bool is a subclass of int)."""
    return type(v) is int


def parse(raw: bytes) -> Optional[Request]:
    """Validate the whole request; None for anything invalid."""
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, RecursionError):   # bad UTF-8 / JSON, over-long ints, deep nesting
        return None
    if not isinstance(doc, dict) or not {"op", "n", "canonical_zero", "args"} <= doc.keys():
        return None
    name, n, canonical, args = doc["op"], doc["n"], doc["canonical_zero"], doc["args"]
    op = OPS.get(name) if isinstance(name, str) else None
    if op is None:
        return None
    if not (is_int(n) and MIN_WIDTH <= n <= MAX_WIDTH) or not isinstance(canonical, bool):
        return None
    if not isinstance(args, list) or len(args) != len(op.roles):
        return None
    if not all(is_int(a) and -ARG_LIMIT < a < ARG_LIMIT for a in args):
        return None
    ring = Ring(n, canonical)
    checked = tuple(ring.word(a) if role == "w" else a for role, a in zip(op.roles, args))
    if not op.accepts(ring, *checked):
        return None
    return Request(op, ring, checked)


def main() -> int:
    try:
        request = parse(sys.stdin.buffer.read())
        result = None if request is None else request.result()
    except Exception:   # safety net: the spec forbids tracebacks and non-zero exits
        result = None
    reply = {"ok": False} if result is None else {"ok": True, "result": result}
    sys.stdout.buffer.write(json.dumps(reply).encode("ascii") + b"\n")
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
