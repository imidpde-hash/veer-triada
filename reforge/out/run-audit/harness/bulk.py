"""Bulk comparison (orchestrator's): many lines per call, exact bytes, exit code and error text.

python bulk.py [rebuilt.py] [seed]. Exits 1 on the first disagreement.
"""
import collections, random, subprocess, sys
from pathlib import Path

NEW = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parents[1] / "build" / "audit_new.py")
rng = random.Random(int(sys.argv[2]) if len(sys.argv) > 2 else 1)
OLD = ["docker", "exec", "-i", "reforge-audit", "/w/x", "audit"]
seen = collections.Counter()


def run(argv, data):
    p = subprocess.run(argv, input=data, capture_output=True, timeout=120)
    return p.returncode, p.stdout, p.stderr


def check(kind, data):
    a, b = run(OLD, data), run([sys.executable, NEW], data)
    if a != b:
        left, right = a[1].splitlines(), b[1].splitlines()
        at = next((i for i, (x, y) in enumerate(zip(left, right)) if x != y), min(len(left), len(right)))
        print("DISAGREE", kind, "at line", at + 1, data.split(b"\n")[at][:200], a[0], a[2][:200], b[0], b[2][:200])
        sys.exit(1)
    seen[kind + " calls"] += 1
    seen["result lines"] += a[1].count(b"\n")
    seen["error: " + (a[2].decode().split(": ", 1)[-1].strip() or "none")] += 1


def good():
    limit = rng.randrange(4080)
    total = rng.randint(0, limit)
    a = rng.randint(0, total)
    word = [total % m for m in (15, 16, 17, 31)]
    for i in rng.sample(range(4), rng.choice((0, 0, 1, 1, 2, 4))):
        word[i] = rng.randrange((15, 16, 17, 31)[i])
    used = rng.choice((total, rng.randrange(4080)))
    return ",".join(map(str, [a, total - a, limit, *word, used]))


# 1. every residue triple, once
check("all residue triples", "\n".join(f"0,0,{rng.randrange(4080)},{x},{y},{z},{rng.randrange(31)},0"
      for x in range(15) for y in range(16) for z in range(17)).encode())
# 2. random valid lines
for _ in range(20):
    check("valid lines", "\n".join(good() for _ in range(10000)).encode())
# 3. every Basic Multilingual Plane character that any rule could call a space, at the ends and inside
for cp in [*range(0x100), 0x1680, 0x180E, *range(0x2000, 0x2070), 0x2800, 0x3000, 0x3164, 0xFEFF, 0xFF10]:
    if cp != 10:
        check("edge characters", f"{chr(cp)}0,0,9,0,0,0,0,0{chr(cp)}\n0,0,9,0{chr(cp)},0,0,0,0\n".encode())
# 4. good lines, then one damaged line
TOKENS = ["", "-1", "+1", "4079", "4080", "4294967295", "4294967296", "9" * 40, "0" * 300 + "7", "1e3", "٣", "²", "15", "16", "17", "31"]
for _ in range(400):
    lines = [good() for _ in range(rng.randrange(60))]
    parts = good().split(",")
    for _ in range(rng.randint(1, 2)):
        parts[rng.randrange(len(parts))] = rng.choice(TOKENS)
    if rng.random() < 0.2:
        parts.pop()
    bad = bytearray(",".join(parts).encode())
    if rng.random() < 0.3:
        bad.insert(rng.randrange(len(bad) + 1), rng.randrange(256))
    check("damaged lines", ("\n".join(lines) + "\n").encode() * bool(lines) + bytes(bad) + b"\n" + good().encode())
print(dict(seen), "disagreements: 0")
