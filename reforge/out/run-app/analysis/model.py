"""Team A only, never to be passed on: a model written from the text of spec.json, to test that text."""
import json
import math
import sys
from fractions import Fraction
from functools import lru_cache
from pathlib import Path


class No(Exception):
    pass


def need(ok):
    if not ok:
        raise No


def u01(n, z, x):
    need(n >= 2)
    r = x % 2**n
    return 0 if z and r == 2**n - 1 else r


def u02(n, z, a, b):
    need(n >= 2)
    s = a % 2**n + b % 2**n
    return u01(n, z, s - 2**n + 1 if s > 2**n - 1 else s)


def u03(n, z, a):
    need(n >= 2)
    return u01(n, z, 2**n - 1 - a % 2**n)


def u05(n, z, a, k):
    need(n >= 2)
    return u01(n, z, sum(2**((i + k) % n) for i in range(n) if a // 2**i % 2))


def low(a):
    t = 0
    while a % 2**(t + 1) == 0:
        t += 1
    return t


def u06(n, z, a):
    need(n >= 2)
    return n if a % 2**n == 0 else low(a % 2**n)


def u07(n, z, a):
    need(n >= 2)
    return a // 2**(n - 1) % 2 == 1


def u08(n, z, v):
    need(n >= 2)
    need(abs(v) <= 2**(n - 1) - 1)
    return v if v >= 0 else 2**n - 1 - abs(v)


def u09(n, z, a):
    need(n >= 2)
    a %= 2**n
    return a if a < 2**(n - 1) else -(2**n - 1 - a)


def u10(n, z, a):
    need(n >= 2)
    return a % 2**n % (2**n - 1)


def u11(x, k):
    need(k >= 1 and x >= 0)
    return x % (2**k - 1)


def u12(x, k):
    need(k >= 1 and x >= 0)
    return x % (2**k + 1)


def ms(n, extra=True):
    need(n >= 2)
    return [2**n - 1, 2**n, 2**n + 1, 2**(n + 1 + n % 2) - 1][:4 if extra else 3]


def u13(n, e, x):
    m = ms(n, e)
    need(0 <= x < m[0] * m[1] * m[2])
    return [x % q for q in m]


def u14(n, e, x):
    m, v = ms(n), 0
    x = (x + [0, 0, 0])[:3]
    big = m[0] * m[1] * m[2]
    for r, q in zip(x, m):
        v += r * (big // q) * pow(big // q, -1, q)
    return v % big


def each(op):
    return lambda n, e, x, y: [op(a, b) % m for a, b, m in zip(x, y, ms(n, e))]


def u18(n, e, x):
    m = ms(n)
    need(e)
    return u14(n, e, x) % m[3] == (x + [0] * 4)[3] % m[3]


@lru_cache(None)
def prime(p):
    return p > 1 and all(p % d for d in range(2, math.isqrt(p) + 1))


def u20(n):
    return [p for p in range(2, n + 1) if prime(p)]


def u21(n):
    out, d = [], 2
    while n > 1:
        if d * d > n:
            d = n
        if n % d == 0:
            out.append(d)
            while n % d == 0:
                n //= d
        d += 1
    return out


def u22(p):
    need(p >= 3 and p % 2)
    if pow(2, p - 1, p) != 1:
        return p - 1
    t = p - 1                       # smallest t: strip primes while the power stays 1
    for q in u21(p - 1):
        while t % q == 0 and pow(2, t // q, p) == 1:
            t //= q
    return t


def u23(x, key):
    return (u12 if key[0] == "neg" else u11)(x, key[1])


@lru_cache(None)
def reach(p):
    t, v = 1, 2 % p
    while v != 1:
        t, v = t + 1, v * 2 % p
    return t // 2 if t % 2 == 0 else t


@lru_cache(None)
def covered(K, L):
    odd = [p for p in u20(L) if p > 2]
    yes = [p for p in odd if reach(p) <= K]
    gap = min([p for p in odd if reach(p) > K], default=L + 1)
    return yes, [p for p in yes if p < gap]


def u24(K, L, N, which=0):
    need(not (N < 0 and K >= 1 and L >= 3))
    return [p for p in covered(K, L)[which] if N % p == 0]


def u30(s, w, e):
    T = float(w) * s
    need(e != 0)
    parts = [T / float(e) / 2, float(w + 1) * s, s, T]
    R = C = 0.0
    for X in parts:
        Y = R + X
        C += (R - Y) + X if abs(R) >= abs(X) else (X - Y) + R
        R = Y
    total = R + C if C != 0 and math.isfinite(C) else R
    return dict(zip(("sync", "execute", "vote", "verify", "total"), [*parts, total]))


def u31(m, t, *s):
    bit = lambda x, v: x // 2**v % 2
    def at(v):
        return bit(m, v) and bit(t, sum(2**i * bit(x, v) for i, x in enumerate(s)))
    return sum(at(v) * 2**v for v in range(110)) - at(110) * 2**110


def u32(values, width):
    need(all(v >= 0 for v in values))
    if not values:
        need(width < 1)
        return []
    need(width >= 0 and all(v < 2**width for v in values))
    return [sum((v // 2**j % 2) * 2**i for i, v in enumerate(values)) for j in range(width)]


def u33(planes, count):
    need(not planes or count >= 0)
    return [sum((p // 2**i % 2) * 2**j for j, p in enumerate(planes)) for i in range(count)]


def u35(n, ds):
    for d in ds:
        if d * d > n:
            return 1
        need(d != 0)
        if n % d == 0:
            return int(Fraction(n, d))
    return 1


def u36(limit):
    need(limit >= 0)
    return [i if i < 2 else next((d for d in range(2, math.isqrt(i) + 1) if i % d == 0), i) for i in range(limit + 1)]


MODEL = {
    "U01": u01, "U02": u02, "U03": u03, "U04": lambda n, z, a, b: u02(n, z, a, u03(n, z, b)), "U05": u05, "U06": u06, "U07": u07,
    "U08": u08, "U09": u09, "U10": u10, "U11": u11, "U12": u12, "U13": u13, "U14": u14, "U15": each(lambda a, b: a + b),
    "U16": each(lambda a, b: a - b), "U17": each(lambda a, b: a * b), "U18": u18, "U19": lambda n, e: ms(n)[3], "U20": u20,
    "U21": u21, "U22": u22, "U23": u23, "U24": u24, "U25": lambda *a: next(iter(u24(*a)), None),
    "U26": lambda *a: next(iter(u24(*a, 1)), None), "U27": lambda _, s, p, q: s * float(p),
    "U28": lambda _, s, p, q: s * float(p) * float(q), "U29": lambda _, s, p, q, c: float(c) * (s * float(p) * float(q)),
    "U30": u30, "U31": u31, "U32": u32, "U33": u33,
    "U34": lambda a, n: max(n, 0) if a == 0 else min(max(n, 0), low(a)), "U35": u35, "U36": u36}


def answer(case):
    try:
        return {"value": MODEL[case["unit"]](*case["args"])}
    except No:
        return {"error": True}


def differ(rows):
    text = lambda v: json.dumps(v, sort_keys=True)
    return [(r["unit"], r["args"], r.get("value", "refused"), a) for r in rows for a in [answer(r)]
            if text(a) != text({"value": r["value"]} if "value" in r else {"error": True})]


if __name__ == "__main__":
    here = Path(__file__).parent
    rows = json.loads((here / "observed.json").read_text("utf-8"))
    wrong = differ(rows)
    print("recorded cases", len(rows), "differences", len(wrong), wrong[:5])
    # invented inputs, varied exactly as the project's fuzzer does, original in the container
    import random
    import time
    root = here.parents[2]
    sys.path.insert(0, str(root / "engine"))
    from reforge import logic
    units, rng = json.loads((here / "units.json").read_text("utf-8")), random.Random(7)
    cases = [{"unit": r["unit"], "args": r["args"]} for r in rows]
    for _ in range(int(sys.argv[1]) if len(sys.argv) > 1 else 5):
        tries = []
        for _ in range(4000):
            c = rng.choice(cases)
            tries.append({"unit": c["unit"], "args": [logic._vary(v, m, rng) if m or isinstance(v, bool) else v
                                                      for v, m in zip(c["args"], units[c["unit"]]["limits"])]})
        start = time.monotonic()
        got = logic.observe(root / "examples" / "triada_app", units, tries)
        took = time.monotonic() - start
        wrong = differ([{**c, **a} for c, a in zip(tries, got)])
        print("invented", len(tries), "refused", sum("error" in a for a in got), "differences", len(wrong), wrong[:3],
              f"original took {took:.1f} s")
