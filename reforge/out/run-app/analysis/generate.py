"""Team A only: writes units.json and cases.jsonl. Facts are computed here from the inputs alone."""
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
R = random.Random(20261223)
U64, I63 = 2**64 - 1, 2**63
W = [1, 100]            # word width of the ring units
OP = [-2**64, 2**101]   # ring operands
C = [1, 42]             # channel width of the residue units
E = [-I63, U64]         # single residues
S = [[-1, 64], [-2, 3000], [-2, 2**126]]
T = [None, [0.0, 1000000.0], [-I63, U64], [-I63, U64]]
UNITS = {
    "U01": ("triada.ring", "Ring.norm", 2, [W, None, OP]),
    "U02": ("triada.ring", "Ring.add", 2, [W, None, OP, OP]),
    "U03": ("triada.ring", "Ring.neg", 2, [W, None, OP]),
    "U04": ("triada.ring", "Ring.sub", 2, [W, None, OP, OP]),
    "U05": ("triada.ring", "Ring.rot", 2, [W, None, OP, [-I63, U64]]),
    "U06": ("triada.ring", "Ring.ctz", 2, [W, None, OP]),
    "U07": ("triada.ring", "Ring.is_negative", 2, [W, None, OP]),
    "U08": ("triada.ring", "Ring.encode", 2, [W, None, [-2**100, 2**100]]),
    "U09": ("triada.ring", "Ring.decode", 2, [W, None, OP]),
    "U10": ("triada.ring", "Ring.residue", 2, [W, None, OP]),
    "U11": ("triada.ring", "fold", 0, [[-2, 2**126], [-1, 126]]),
    "U12": ("triada.ring", "nfold", 0, [[-2, 2**126], [-1, 126]]),
    "U13": ("triada.rns", "RNS.to_rns", 2, [C, None, [-2, 2**126]]),
    "U14": ("triada.rns", "RNS.from_rns", 2, [C, None, E]),
    "U15": ("triada.rns", "RNS.add", 2, [C, None, E, E]),
    "U16": ("triada.rns", "RNS.sub", 2, [C, None, E, E]),
    "U17": ("triada.rns", "RNS.mul", 2, [C, None, E, E]),
    "U18": ("triada.rns", "RNS.consistent", 2, [C, None, E]),
    "U19": ("triada.rns", "RNS._pick_redundant", 2, [[-1, 124], None]),
    "U20": ("triada.sieve", "primes_upto", 0, [[-3, 10000]]),
    "U21": ("triada.sieve", "_prime_factors", 0, [[-5, 2**36]]),
    "U22": ("triada.sieve", "order_of_two", 0, [[-5, 2**36]]),
    "U23": ("triada.sieve", "FoldSieve.residue", 0, [[-2, 2**126], [-1, 126]]),
    "U24": ("triada.sieve", "FoldSieve.divisors", 2, S),
    "U25": ("triada.sieve", "FoldSieve.smallest_hit", 2, S),
    "U26": ("triada.sieve", "FoldSieve.smallest_certain", 2, S),
    "U27": ("triada.timing", "Timing.beat_s", 4, T),
    "U28": ("triada.timing", "Timing.instr_s", 4, T),
    "U29": ("triada.timing", "Timing.time", 4, [*T, [-I63, U64]]),
    "U30": ("triada.timing", "nuclear_trigger_budget", 0, T[1:]),
    "U31": ("triada_rtl.gatesim", "_lut4", 0, [[-2**100, 2**100], [-70000, 2**17]] + [[-2**100, 2**100]] * 4),
    "U32": ("triada_rtl.gatesim", "_pack", 0, [[-1, 2**40], [-1, 64]]),
    "U33": ("triada_rtl.gatesim", "_unpack", 0, [[0, 2**100], [-1, 64]]),
    "U34": ("triada.verify", "_ctz_reference", 0, [[-2**64, 2**100], [-2, 130]]),
    "U35": ("triada.verify", "_lpd_trial", 0, [[-5, U64], [-3, 2**32]]),
    "U36": ("triada.verify", "_spf_table", 0, [[-3, 3000]]),
}
CASES, SEEN = [], set()


def put(unit, *args, bits=None):
    key = json.dumps([unit, args])
    if key not in SEEN:
        SEEN.add(key)
        CASES.append({"unit": unit, "args": list(args), **({"bits": [int(b) for b in bits]} if bits else {})})


def width():
    return R.choice([2, 3, 4, 5, 8, 13, 16, 31, 32, 33, 47, 63, 64, 65, 80, 99, 100, R.randint(2, 100)])


def operand(n):
    m = (1 << n) - 1
    return R.choice([0, 1, m, m - 1, m + 1, m + 2, 1 << n - 1, (1 << n - 1) - 1, (1 << n - 1) + 1, -1, -2, -m,
                     R.getrandbits(n), R.getrandbits(n), R.getrandbits(n), R.getrandbits(n), R.getrandbits(n + 1),
                     -R.getrandbits(min(n, 63)), 1 << R.randrange(n), R.getrandbits(n) & m << R.randrange(n) & m])


def ring():
    for unit in ("U01", "U02", "U03", "U04", "U05", "U06", "U07", "U08", "U09", "U10"):
        two = unit in ("U02", "U04")
        for flag in (True, False):
            for n in (2, 3, 4) if not two else (2, 3):       # small words completely
                for a in range(-1, (1 << n) + 1):
                    for b in range(1 << n) if two else range(-n, n + 1) if unit == "U05" and n < 4 else (0,):
                        ring_case(unit, n, flag, a, b)
            for n in (1, 0, -1):
                ring_case(unit, n, flag, 1, 1)
            for n in (8, 32, 64, 65, 100):
                m, h = (1 << n) - 1, 1 << n - 1
                for a in (0, 1, h - 1, h, h + 1, m - 1, m, m + 1, -1, -h + 1, -h):
                    ring_case(unit, n, flag, a, R.choice([0, 1, m, h, m - a if 0 <= a <= m else 5]))
        for _ in range(60):
            n = width()
            ring_case(unit, n, R.random() < .5, operand(n), operand(n))


def ring_case(unit, n, flag, a, b):
    if unit in ("U02", "U04"):
        put(unit, n, flag, a, b)
    elif unit == "U05":
        put(unit, n, flag, a, R.choice([b, R.randint(-3 * abs(n) - 3, 3 * abs(n) + 3)]) if abs(b) > 200 else b)
    elif unit == "U07" and n >= 2:
        put(unit, n, flag, a, bits=[a >> (n - 1) & 1, not 0 <= a < 1 << n, flag])
    elif unit == "U08" and n >= 2:
        put(unit, n, flag, R.choice([a, a >> 1, -(a >> 1)]) if n > 8 else a)
        if n <= 8:
            put(unit, n, flag, -a)
    else:
        put(unit, n, flag, a)


def folds():
    for unit in ("U11", "U12", "U23"):
        def add(x, k):
            if unit == "U23":
                put(unit, x, [R.choice(["neg", "cyc"]), k])
            else:
                put(unit, x, k)
        for k in (1, 2, 3, 5):
            for x in range(20):
                add(x, k)
        for x, k in ((-1, 3), (-2, 1), (0, 0), (5, 0), (5, -1), (-1, 0), (0, 1), (2**126, 126), (2**126 - 1, 126)):
            add(x, k)
        for _ in range(110):
            k = R.choice([R.randint(1, 126), R.randint(1, 40)])
            m = (1 << k) + R.choice([-1, 1])
            top = 2**126
            add(min(top, max(0, R.choice([R.getrandbits(126), R.getrandbits(64), R.getrandbits(32), m, m - 1, m + 1,
                                          m * R.getrandbits(20), m * R.getrandbits(20) + 1, 1 << k, (1 << k) - 1]))), k)
    for x, key in ((100, ["other", 5]), (100, ["", 5]), (100, ["NEG", 5]), (100, ["neg", 5]), (100, ["cyc", 5])):
        put("U23", x, key)


def moduli(n):
    k = n + 1 + n % 2
    return [2**n - 1, 2**n, 2**n + 1, 2**k - 1], k


def join(three, n):
    """Own reconstruction by stepping through channels (mixed radix)."""
    value, step = 0, 1
    for r, m in zip(three, moduli(n)[0]):
        value += step * ((r - value) * pow(step, -1, m) % m)
        step *= m
    return value


def facts(r, n):
    ms, k = moduli(n)
    full = (list(r) + [0] * 4)[:4]
    differs = join(full[:3], n) % ms[3] ^ full[3] % ms[3]
    return [differs & (1 << k // 2) - 1 == 0, differs >> k // 2 == 0,
            all(0 <= x < m for x, m in zip(r, ms)), len(r) == 4]


def channels():
    widths = [2, 3, 4, 5, 7, 8, 10, 11, 15, 16, 20, 21, 22, 31, 32, 33, 41, 42]
    for n in widths:
        M = (2**n - 1) * 2**n * (2**n + 1)
        for x in (0, 1, M - 1, M, -1, M // 2, R.randrange(M), R.randrange(M), R.randrange(M)):
            put("U13", n, R.random() < .6, x)
    for unit in ("U13", "U14", "U15", "U16", "U17", "U18"):
        for n in (1, 0, -1):
            for flag in (True, False):
                put(unit, n, flag, *([5] if unit == "U13" else [[1, 1, 1]] * (1 if unit in ("U14", "U18") else 2)))
    for n in (2, 3):
        for x in range(0, (4**n - 1) * 2**n + 1, 7):
            put("U13", n, True, x)
    def vector(n, flag, wild=.2):
        ms = moduli(n)[0][:3 + flag]
        size = R.choice([3 + flag] * 6 + [0, 1, 2, 3, 4, 5])
        return [R.choice([-1, m, m + 1, -m, U64, -I63, R.getrandbits(64)]) if R.random() < wild else
                R.choice([0, 1, m - 1, R.randrange(m), R.randrange(m), R.randrange(m)])
                for m in (ms + [9, 9, 9])[:size]]
    for _ in range(100):
        n, flag = R.choice(widths), R.random() < .6
        put("U14", n, flag, vector(n, flag))
        for unit in ("U15", "U16", "U17"):
            n, flag = R.choice(widths), R.random() < .6
            put(unit, n, flag, vector(n, flag), vector(n, flag))
    for _ in range(12):
        put("U18", R.choice(widths), False, [1, 1, 1])
    for combo in range(16):
        want = [bool(combo >> i & 1) for i in range(4)]
        for n in widths:
            r = wanted(n, want)
            put("U18", n, True, r, bits=facts(r, n))
    for n in (2, 3, 8, 16):
        M = (4**n - 1) * 2**n
        for x in (0, 1, M - 1, M, M + 1, 2 * M, R.randrange(M)):    # legal and too large numbers
            r = [x % m for m in moduli(n)[0]]
            put("U18", n, True, r, bits=facts(r, n))
    for r in ([], [0], [5], [0, 0, 0], [0, 0, 0, 0, 7]):
        put("U18", 8, True, r, bits=facts(r, 8))
    for n in [*range(-1, 125)]:
        put("U19", n, n % 3 != 0)


def wanted(n, want):
    """A list that shows exactly the wanted facts."""
    ms, k = moduli(n)
    M, half = ms[0] * ms[1] * ms[2], k // 2
    while True:
        x = R.randrange(M)
        low = 0 if want[0] else R.randrange(1, 1 << half)
        high = 0 if want[1] else R.randrange(1, 1 << k - half)
        delta = low | high << half
        short = not want[3] and R.random() < .5
        if short:                                   # three entries: the fourth counts as zero
            if delta == ms[3]:
                continue
            x = delta + ms[3] * R.randrange(max(1, (M - delta) // ms[3]))
        r = [x % m for m in ms]
        r[3] ^= delta
        if short:
            r = r[:3]
        elif not want[3]:
            r += [R.randint(-9, 9) for _ in range(R.randint(1, 2))]
        if not want[2]:
            i = R.randrange(min(len(r), 4))
            r[i] += ms[i] * R.choice([-2, -1, 1, 2, 3])
        if facts(r, n) == want:
            return r


def sieve():
    for n in (*range(-3, 32), 48, 49, 50, 96, 97, 100, 120, 121, 122, 168, 169, 997, 1000, 5000, 9999, 10000):
        put("U20", n)
    for n in (*range(-5, 62), 2**36, 2**36 - 1, 2**36 - 5, 2**35, 3**22, 1000003, 65537, 65536, 999983 * 2, 46337**2):
        put("U21", n)
    for p in (*range(-5, 80), 341, 561, 645, 1105, 1387, 1729, 1905, 2047, 4369, 8191, 65537, 131071, 524287, 1093,
              1093**2, 3511, 3511**2, 2**31 - 1, 2**36 - 5, 2**36 - 1, 2**36, 2**35 + 1, 4294967297):
        put("U22", p)
    for _ in range(50):
        put("U21", R.randrange(2**R.randint(6, 36)))
        put("U22", R.randrange(2**R.randint(6, 36)) | 1)
    for unit in ("U24", "U25", "U26"):
        for K in (-1, 0, 1, 2, 5, 31, 64):
            for limit in (-2, 0, 1, 2, 3, 4, 7, 11, 37, 3000):
                put(unit, K, limit, R.choice([0, 3, 35, 2 * 3 * 5 * 7 * 11 * 13, 37, 1, 2**32 - 1]))
            put(unit, K, 100, -1)
            put(unit, K, 2, -2)
        for K, limit in ((31, 3000), (64, 3000), (31, 1000), (12, 200), (3, 50), (18, 500)):
            for N in (0, 1, 2, 4, 9, 37, 59, 83, 101 * 103, 2**126, 2**32 - 1, 2**64 - 1, 641 * 6700417, 1093, 2047, -1):
                put(unit, K, limit, N)
        for _ in range(60):
            N = 1
            for _ in range(R.randint(1, 6)):
                N *= R.choice([3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 73, 89, 127, 233, 241,
                               257, 331, 683, 1103, 1801, 2089, 2, 4])
            put(unit, R.choice([31, 31, 10, 64, R.randint(1, 64)]), R.choice([3000, 100, R.randint(3, 3000)]),
                R.choice([N, N, N, N + 2, R.getrandbits(126), R.getrandbits(32)]))


def clocks():
    whole = [0, 1, 4, 32, 36, -1, -7, 3, 1000000, 2**53 + 1, U64, -I63, U64 - 1, 2**53 - 1]
    real = [8.5e-6, 8.5e-12, 0.1, 0.0, 1.0, 3.3e-7, 1000000.0, 0.3, 1e-300, 5e-324]
    for unit, count in (("U27", 2), ("U28", 2), ("U29", 3), ("U30", 2)):
        def add(s, *ints):
            put(unit, *([] if unit == "U30" else [R.choice(["a", "", "clock", "пример"])]), s, *ints)
        for s in real:
            for i in (32, 0, -1, 36):
                add(s, i, *[R.choice([4, 1, 3, 0, -2]) for _ in range(count - 1)])
        for _ in range(90):
            add(R.choice([*real, R.random(), R.random() * 10 ** R.randint(-14, 6)]),
                *[R.choice([*whole, R.randint(1, 100), R.randint(1, 100), R.getrandbits(40)]) for _ in range(count)])
    for i in (0, 1, 32):
        put("U30", 0.1, i, 0)


def planes():
    for init in (0, 1, 0x8000, 0xFFFF, 0xCAFE, 0x6996, 0x10000, -1, -2, 70000):
        full = 2**16 - 1
        put("U31", full, init, 0xAAAA, 0xCCCC, 0xF0F0, 0xFF00)      # all 16 choices at once
        put("U31", 1, init, *[R.getrandbits(1) for _ in range(4)])
        put("U31", 0, init, 1, 2, 3, 4)
        put("U31", 0b1011, init, *[R.getrandbits(6) for _ in range(4)])
        put("U31", -1, init, *[R.randint(-9, 9) for _ in range(4)])
    for _ in range(60):
        w = R.choice([1, 8, 32, 64, 100])
        put("U31", R.choice([(1 << w) - 1, R.getrandbits(w), -R.getrandbits(w)]), R.randint(-70000, 2**17),
            *[R.choice([1, 1, 1, -1]) * R.getrandbits(w) for _ in range(4)])
    for args in (([], -1), ([], 0), ([], 1), ([], 5), ([0], 0), ([0, 0], 0), ([1], 0), ([0], -1), ([-1], 4), ([1, -1], 4),
                 ([16], 4), ([15], 4), ([0, 15, 16], 4), ([1], 1), ([2**40 - 1], 40), ([2**40], 40), ([2**40], 41), ([5], 64)):
        put("U32", *args)
    for args in (([], -1), ([], 0), ([], 1), ([], 5), ([0], 0), ([7, 5], 0), ([0], -1), ([5], -1), ([5], 3), ([5], 2),
                 ([5], 8), ([1, 2, 3], 2), ([2**100], 64), ([2**100 - 1, 1], 64)):
        put("U33", *args)
    for _ in range(60):
        w = R.randint(1, 41)
        put("U32", [R.getrandbits(R.randint(1, w)) for _ in range(R.randint(1, 70))], w + R.choice([0, 0, 0, 5, 20, -1]))
        count = R.randint(1, 64)
        put("U33", [R.getrandbits(R.choice([count, count, count + 9, 3])) for _ in range(R.randint(1, 60))], count)


def references():
    for a in (0, 1, 2, 8, 12, -1, -8, 2**64, 2**100, -2**64):
        for n in (-2, 0, 1, 2, 3, 4, 63, 64, 65, 100, 130):
            put("U34", a, n)
    for _ in range(40):
        put("U34", R.getrandbits(60) << R.randrange(40), R.randint(0, 130))
    few = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31]
    for n in (*range(-5, 40), 961, 899, 1024, 2**32 - 1, 2**64 - 1, 2**64 - 59):
        put("U35", n, few)
    for args in ((10, []), (10, [0]), (-1, [0]), (0, [0]), (10, [3, 0]), (10, [2, 0]), (9, [3]), (8, [3]), (10, [-2]), (10, [-3, 2]),
                 (12, [4, 3]), (12, [3, 2]), (-4, [-2]), (3, [1]), (1, [1]), (0, [1]), (5, [7, 5]), (9, [-3]), (0, []),
                 (2**64 - 1, [2**32]), (2**64 - 1, [2**32 - 1]), ((2**32 - 5)**2, [2**32 - 5])):
        put("U35", *args)
    for _ in range(50):
        put("U35", R.choice([R.choice(few) * R.choice(few) * R.getrandbits(R.randint(1, 50)), R.getrandbits(32)]),
            few[:R.randint(3, 11)])
    for n in (*range(-3, 30), 48, 49, 50, 100, 120, 121, 169, 500, 961, 1000, 2209, 2999, 3000):
        put("U36", n)


for part in (ring, folds, channels, sieve, clocks, planes, references):
    part()
names = ("module", "name", "init", "limits")
(HERE / "units.json").write_text(json.dumps({k: dict(zip(names, v)) for k, v in UNITS.items()}, indent=1), "utf-8")
(HERE / "cases.jsonl").write_text("".join(json.dumps(c) + "\n" for c in CASES), "utf-8", newline="\n")
print(len(CASES))
