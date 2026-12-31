"""Генератор тестовых векторов для RTL Ф1 из эталонной модели Ф0.

Запуск из папки app:  python -m triada.vectors
Файлы пишутся в rtl/vectors/ (в git не входят, воспроизводятся по зерну 20261029).

Формат строк (всё в hex, через пробел):
  ring_alu_n*.vec:  op a b k y        op: 0 ADD, 1 SUB, 2 NEG, 3 ROT, 4 CTZ
  fold_w32.vec:     k x fold nfold    fold = x mod (2^k - 1), nfold = x mod (2^k + 1)
"""

import random
from pathlib import Path

from .ring import Ring, fold, nfold

SEED = 20261029
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "rtl" / "vectors"

OP_ADD, OP_SUB, OP_NEG, OP_ROT, OP_CTZ = range(5)


def alu_expected(ring: Ring, op: int, a: int, b: int, k: int) -> int:
    if op == OP_ADD:
        return ring.add(a, b)
    if op == OP_SUB:
        return ring.sub(a, b)
    if op == OP_NEG:
        return ring.neg(a)
    if op == OP_ROT:
        return ring.rot(a, k)
    if op == OP_CTZ:
        return ring.ctz(a)
    raise ValueError(op)


def alu_edges(n: int) -> list:
    mask = (1 << n) - 1
    sign = 1 << (n - 1)
    return sorted({0, 1, 2, mask, mask - 1, sign, sign - 1, sign + 1,
                   0xAAAAAAAA & mask, 0x55555555 & mask})


def alu_cases_exhaustive(n: int):
    """Полный перебор для малой ширины: все пары для ADD/SUB, все слова для остальных."""
    size = 1 << n
    for a in range(size):
        for b in range(size):
            yield OP_ADD, a, b, 0
            yield OP_SUB, a, b, 0
    for a in range(size):
        yield OP_NEG, a, 0, 0
        yield OP_CTZ, a, 0, 0
        for k in range(n):
            yield OP_ROT, a, 0, k


def alu_cases_random(n: int, rng: random.Random, count: int):
    mask = (1 << n) - 1
    edges = alu_edges(n)
    for a in edges:
        for b in edges:
            yield OP_ADD, a, b, 0
            yield OP_SUB, a, b, 0
        yield OP_NEG, a, 0, 0
        yield OP_CTZ, a, 0, 0
        for k in range(n):
            yield OP_ROT, a, 0, k
    for _ in range(count):
        a, b = rng.getrandbits(n), rng.getrandbits(n)
        yield OP_ADD, a, b, 0
        yield OP_SUB, a, b, 0
        yield OP_NEG, a, 0, 0
        yield OP_ROT, a, 0, rng.randrange(n)
        yield OP_CTZ, (rng.getrandbits(n) << rng.randrange(n)) & mask, 0, 0


def write_alu(n: int, cases, path: Path) -> int:
    ring = Ring(n, canonical_zero=True)
    count = 0
    with open(path, "w", newline="\n") as f:
        for op, a, b, k in cases:
            y = alu_expected(ring, op, a, b, k)
            f.write(f"{op:x} {a:x} {b:x} {k:x} {y:x}\n")
            count += 1
    return count


def fold_x_values(k: int, rng: random.Random, count: int) -> list:
    full = (1 << 32) - 1
    m = (1 << k) - 1
    edges = {0, 1, full, 1 << 31, 0xAAAAAAAA, 0x55555555, 0xFFFF0000, 0x0000FFFF,
             m, m + 1, m + 2, (m * m) & full, (m << k) & full, (m + 2) * 3 & full}
    xs = sorted(e & full for e in edges)
    xs += [rng.getrandbits(32) for _ in range(count)]
    return xs


def write_fold(rng: random.Random, path: Path, per_k: int = 300) -> int:
    count = 0
    with open(path, "w", newline="\n") as f:
        for k in range(1, 33):
            for x in fold_x_values(k, rng, per_k):
                f.write(f"{k:x} {x:x} {fold(x, k):x} {nfold(x, k):x}\n")
                count += 1
    return count


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    n32 = write_alu(32, alu_cases_random(32, rng, 5000), OUT / "ring_alu_n32.vec")
    n8 = write_alu(8, alu_cases_exhaustive(8), OUT / "ring_alu_n8.vec")
    nf = write_fold(rng, OUT / "fold_w32.vec")
    print(f"ring_alu_n32.vec: {n32} строк")
    print(f"ring_alu_n8.vec:  {n8} строк (полный перебор)")
    print(f"fold_w32.vec:     {nf} строк")
    print(f"папка: {OUT}")


if __name__ == "__main__":
    main()
