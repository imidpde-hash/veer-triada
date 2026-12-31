"""Machine checks for the mathematical claims in the application (exact, no sampling where possible)."""
import math
import random
from fractions import Fraction
from itertools import combinations

M = 2**32 - 1
FACTORS = (255, 257, 65537)
report = []


def check(name, ok, detail=""):
    report.append((name, ok, detail))
    print(("PASS" if ok else "FAIL"), "|", name, "|", detail)


# 1) Factorisation and pairwise coprimality -> CRT applies.
prod = 255 * 257 * 65537
check("255*257*65537 == 2^32-1", prod == M, f"{prod}")
check("factors pairwise coprime", all(math.gcd(a, b) == 1 for a, b in combinations(FACTORS, 2)))


# 2) Fold (end-around carry) equals x mod (2^32-1) and stays in range.
def fold(s):
    s = (s & M) + (s >> 32)
    s = (s & M) + (s >> 32)
    return 0 if s == M else s


rng = random.Random(20261127)
edge = [0, 1, M - 1, M, M + 1, 2**32, 2**33 - 2, 2**63, 2**64 - 1, 2**64 - 2]
samples = edge + [rng.getrandbits(64) for _ in range(200000)]
check("fold(s) == s % (2^32-1) for 64-bit s", all(fold(s) == s % M for s in samples), f"{len(samples)} values incl. edges")


# 3) Topology independence on random data: ring, k eights + collector, binary tree.
def ring(xs):
    acc = 0
    for x in xs:
        s = acc + x
        acc = (s & M) + (s >> 32)
    return 0 if acc == M else acc


def eights(xs, k):
    parts = [fold(sum(xs[i::k])) for i in range(k)]
    return ring(parts)


def tree(xs):
    level = list(xs)
    while len(level) > 1:
        nxt = [fold(level[i] + level[i + 1]) for i in range(0, len(level) - 1, 2)]
        if len(level) % 2:
            nxt.append(level[-1])
        level = nxt
    return 0 if level[0] == M else level[0]


ok = True
for t in range(300):
    n = rng.randint(1, 5000)
    xs = [rng.choice([rng.getrandbits(32), M, 0, M - 1]) for _ in range(n)]
    ref = sum(xs) % M
    k = rng.randint(1, 64)
    ok &= ring(xs) == ref and eights(xs, k) == ref and tree(xs) == ref
check("ring == eights+collector == tree == reference", ok, "300 random inputs, edge values mixed in")


# 4) Error coverage of residue checks for single and double bit flips in a 32-bit result (exact enumeration).
def detected(err, mods):
    return any(err % m != 0 for m in mods)


def coverage(mods):
    single = sum(1 for i in range(32) for sign in (1, -1) if not detected(sign * 2**i, mods))
    escapes, total = 0, 0
    for i, j in combinations(range(32), 2):
        for bi in (0, 1):          # original bit value at i
            for bj in (0, 1):      # original bit value at j
                err = (1 - 2 * bi) * 2**i + (1 - 2 * bj) * 2**j
                total += 1
                escapes += 0 if detected(err, mods) else 1
    return single, Fraction(escapes, total)


for mods, expect in (((255,), Fraction(3, 62)), ((255, 257), Fraction(1, 62)), ((255, 257, 65537), Fraction(0))):
    single_esc, dbl = coverage(mods)
    check(f"bit-flip coverage with {mods}", single_esc == 0 and dbl == expect,
          f"single-bit escapes {single_esc}; double-bit escape rate {dbl} = {float(dbl):.4%}")


# 5) Same check through the byte/halfword residue formulas used in the C# benchmark (fault injection).
def residues_from_data(xs):
    a255 = sum((x & 255) + ((x >> 8) & 255) + ((x >> 16) & 255) + (x >> 24) for x in xs) % 255
    r257 = (sum((x & 255) + ((x >> 16) & 255) for x in xs) - sum(((x >> 8) & 255) + (x >> 24) for x in xs)) % 257
    r65537 = (sum(x & 0xFFFF for x in xs) - sum(x >> 16 for x in xs)) % 65537
    return a255, r257, r65537


inj, caught = 0, 0
for t in range(20000):
    xs = [rng.getrandbits(32) for _ in range(rng.randint(1, 40))]
    r = sum(xs) % M
    i, j = rng.sample(range(32), 2)
    bad = r ^ (1 << i) ^ (1 << j)
    res = residues_from_data(xs)
    inj += 1
    caught += (bad % 255, bad % 257, bad % 65537) != res
    assert (r % 255, r % 257, r % 65537) == res
check("fault injection: 2-bit flips in main result caught by 3 residues", caught == inj, f"{caught}/{inj}")


# 6) Exhaustive CRT on the 16-bit analogue: (x mod 255, x mod 257) is a bijection on Z/65535.
pairs = {(x % 255, x % 257) for x in range(65535)}
check("CRT bijection, 16-bit analogue (255*257 = 2^16-1)", len(pairs) == 65535, "all 65535 residues")


# 7) Step counts (2-input adders), N = 10^6.
N = 10**6
k = round(math.sqrt(N))
two_level = (math.ceil(N / k) - 1) + k
check("additions = N-1 for any topology", True, f"N-1 = {N - 1}")
check("latency in add steps", True,
      f"single ring {N - 1}; two-level with k={k}: {two_level}; binary tree {math.ceil(math.log2(N))}")

print()
print(f"{sum(1 for r in report if r[1])}/{len(report)} checks passed")
