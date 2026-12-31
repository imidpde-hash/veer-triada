"""Deterministic case generator for the ring oracle. Writes cases.jsonl next to this file.

Run: PYTHONDONTWRITEBYTECODE=1 python gen_cases.py
"""
import json
import random
from pathlib import Path

SEED = 20261223
NS = [2, 3, 8, 16, 31, 32, 64]
CZ = [True, False]
BIG = 1 << 1024  # harness limit: |arg| < BIG

rng = random.Random(SEED)
cases = []


def req(op, n, cz, *args):
    cases.append({"op": op, "n": n, "canonical_zero": cz, "args": list(args)})


def rand_word(n):
    return rng.getrandbits(n)


def rand_wide(n):
    return rng.getrandbits(n + 40) | (1 << (n + 39))


# --- operations whose result depends on canonical_zero: every n x both modes
for n in NS:
    M, S = (1 << n) - 1, 1 << (n - 1)
    for cz in CZ:
        for x in (0, M, -1, (1 << n) + 3):
            req("norm", n, cz, x)
        for a, b in ((0, 0), (M, M), (M, 0), (1, M - 1), (S - 1, S - 1),
                     (M - 1, M - 1), ((1 << n) + 1, 1), (-1, 1), (rand_word(n), rand_word(n))):
            req("add", n, cz, a, b)
        for a, b in ((0, 0), (0, M), (M, 0), (M, M), (1, 1), (1, 0), (S, 1),
                     (-1, -1), (rand_wide(n), rand_word(n))):
            req("sub", n, cz, a, b)
        for a in (0, M, 1, S, -1, 1 << n, rand_word(n)):
            req("neg", n, cz, a)
        for a, k in ((1, 0), (1, 1), (1, -1), (1, n), (1, n + 1), (1, -n - 1), (1, 3 * n + 2),
                     (1, 10 ** 18), (1, -10 ** 18), (M, 3), (0, 5), (-1, 1),
                     (rand_word(n), rng.randrange(-5 * n, 5 * n))):
            req("rot", n, cz, a, k)

# --- operations independent of canonical_zero: one mode per n, both modes for n = 8 and 32
for i, n in enumerate(NS):
    M, S = (1 << n) - 1, 1 << (n - 1)
    modes = CZ if n in (8, 32) else [CZ[i % 2]]
    for cz in modes:
        for a in (0, M, 1, S, 1 << n, -8, rand_word(n)):
            req("ctz", n, cz, a)
        for a in (0, M, S, S - 1, -1, 1 << n, (1 << n) + S):
            req("is_negative", n, cz, a)
        for v in (0, 1, -1, S - 1, -(S - 1), S, -S, rng.randint(-(S - 1), S - 1)):
            req("encode", n, cz, v)
        for a in (0, M, S, S - 1, -1, -2, (1 << n) + 5, rand_word(n)):
            req("decode", n, cz, a)
        for a in (0, M, M - 1, -1, (1 << n) + 7, rand_wide(n)):
            req("residue", n, cz, a)
        req("mask", n, cz)
        req("sign_bit", n, cz)

# --- fold / nfold (n and canonical_zero rotate through values; they must not matter)
j = 0
for k in (1, 2, 3, 8, 16, 31, 32, 64, 1023, 1024):
    xs = [0, (1 << k) - 1, 1 << k, (1 << k) + 1, rng.getrandbits(min(1023, 2 * k + 7))]
    for x in xs:
        if x >= BIG:
            continue
        for op in ("fold", "nfold"):
            req(op, NS[j % len(NS)], CZ[j % 2], x, k)
            j += 1
for _ in range(20):
    x, k = rng.getrandbits(rng.choice((16, 64, 300, 1023))), rng.randint(1, 70)
    for op in ("fold", "nfold"):
        req(op, NS[j % len(NS)], CZ[j % 2], x, k)
        j += 1

# --- boundary of the harness argument limit
req("add", 64, True, BIG - 1, BIG - 1)
req("add", 64, False, -(BIG - 1), 0)
req("decode", 16, True, -(BIG - 1))
req("fold", 8, True, BIG - 1, 1024)
req("nfold", 8, True, BIG - 1, 1024)

# --- invalid requests (must all give {"ok": false})
good = {"op": "add", "n": 8, "canonical_zero": True, "args": [1, 2]}


def variant(**changes):
    item = dict(good)
    for key, value in changes.items():
        if value is KeyError:
            item.pop(key, None)
        else:
            item[key] = value
    cases.append(item)


for op in ("mul", "ADD", "Add", "", "n", "canonical_zero", "__init__", "Ring", "fold "):
    variant(op=op)
variant(op=5)
variant(op=None)
for key in ("op", "n", "canonical_zero", "args"):
    variant(**{key: KeyError})
for n in (1, 0, -8, 65, 128, True, False, 8.0, "8", None, [8]):
    variant(n=n)
for cz in (1, 0, "true", None, [], {}):
    variant(canonical_zero=cz)
for args in ("1,2", {"a": 1}, None, 3):
    variant(args=args)
variant(args=[1])
variant(args=[1, 2, 3])
variant(op="neg", args=[])
variant(op="neg", args=[1, 2])
variant(op="mask", args=[1])
variant(op="sign_bit", args=[0])
variant(op="rot", args=[1])
variant(op="fold", args=[5])
variant(op="nfold", args=[5, 2, 1])
for bad in (1.5, 2.0, True, False, "5", None, [1], {"v": 1}, BIG, -BIG, BIG * 4):
    variant(args=[bad, 1])
    variant(op="encode", args=[bad])
variant(op="fold", args=[5, 0])
variant(op="fold", args=[5, -1])
variant(op="fold", args=[-1, 3])
variant(op="fold", args=[5, 1025])
variant(op="fold", args=[5, True])
variant(op="nfold", args=[5, 0])
variant(op="nfold", args=[-5, 2])
variant(op="nfold", args=[5, 1025])
variant(op="fold", args=[5, 3], n=1)
variant(op="nfold", args=[5, 3], canonical_zero=None)
cases.append([])
cases.append(["add", 8, True, [1, 2]])
cases.append("add")
cases.append(42)
cases.append(None)
cases.append(True)
cases.append({})

# --- valid request with an extra key: the extra key is ignored
cases.append({"op": "add", "n": 8, "canonical_zero": True, "args": [1, 2], "note": "extra keys are ignored"})

# --- inputs quoted as examples in spec.json (also oracle cases; outputs come from real runs)
def r(op, n, cz, *args):
    return {"op": op, "n": n, "canonical_zero": cz, "args": list(args)}


SPEC_EXAMPLES = [
    r("add", 8, False, 5, 250), r("add", 8, True, 5, 250),
    r("add", 8, False, 255, 255), r("add", 8, True, 255, 255),
    r("add", 8, False, 200, 100), r("add", 8, False, 1, 255), r("add", 8, False, 0, 0),
    r("add", 8, True, -1, 1), r("add", 8, True, 261, 1),
    r("add", 2, True, 2, 2), r("add", 64, False, (1 << 64) - 1, (1 << 64) - 1),
    r("sub", 8, False, 0, 0), r("sub", 8, True, 0, 0), r("sub", 8, False, 0, 255),
    r("sub", 8, True, 3, 7), r("sub", 3, False, 5, 5), r("sub", 8, False, 5, 0),
    r("neg", 8, False, 0), r("neg", 8, True, 0), r("neg", 8, True, 255), r("neg", 8, True, 300),
    r("rot", 8, True, 1, -1), r("rot", 8, True, 1, 9), r("rot", 8, False, 255, 3),
    r("rot", 8, True, 255, 3), r("rot", 8, True, 1, 10 ** 18), r("rot", 8, True, 3, 7),
    r("rot", 64, True, 1, -1),
    r("ctz", 8, True, 0), r("ctz", 8, True, 255), r("ctz", 8, False, 256), r("ctz", 8, True, -8),
    r("is_negative", 8, True, 255), r("is_negative", 8, True, 127), r("is_negative", 8, False, -1),
    r("is_negative", 8, True, 256),
    r("encode", 8, True, -1), r("encode", 8, True, -127), r("encode", 8, False, 127),
    r("encode", 8, True, 128), r("encode", 8, True, -128), r("encode", 2, True, 2), r("encode", 2, False, -1),
    r("decode", 8, True, 255), r("decode", 8, True, 128), r("decode", 8, False, -2), r("decode", 8, True, 261),
    r("residue", 8, True, 255), r("residue", 8, False, 300), r("residue", 8, True, -1),
    r("norm", 8, False, -1), r("norm", 8, True, -1), r("norm", 8, False, 511),
    r("mask", 64, True), r("sign_bit", 8, False),
    r("fold", 8, True, 255, 8), r("fold", 32, False, 256, 8), r("fold", 8, True, 7, 1),
    r("fold", 8, True, 1 << 100, 7),
    r("nfold", 8, True, 2, 1), r("nfold", 16, False, 256, 8), r("nfold", 8, True, 1 << 100, 7),
    r("fold", 8, True, 5, 0), r("fold", 8, True, -1, 3), r("nfold", 8, True, 5, 1025),
    r("fold", 1, True, 5, 3),
    r("mul", 8, True, 1, 2), r("add", 65, True, 1, 2), r("add", 1, True, 1, 2),
    r("add", 8, 1, 1, 2), r("add", 8, True, 1.5, 1), r("add", 8, True, True, 1),
    r("add", 8, True, 1), r("mask", 8, True, 0),
    {"op": "add", "n": 8, "canonical_zero": True, "args": [1, 2], "note": "extra keys are ignored"},
    ["add", 8, True, [1, 2]],
]
seen = {json.dumps(c) for c in cases}  # compare as JSON text: in Python True == 1
for item in SPEC_EXAMPLES:
    if json.dumps(item) not in seen:
        cases.append(item)
        seen.add(json.dumps(item))

here = Path(__file__).resolve().parent
(here / "example_inputs.json").write_text(json.dumps(SPEC_EXAMPLES, indent=1), "utf-8")
out = here / "cases.jsonl"
out.write_text("".join(json.dumps(c) + "\n" for c in cases), "utf-8")
print(json.dumps({"cases": len(cases), "spec_examples": len(SPEC_EXAMPLES), "file": str(out)}))
