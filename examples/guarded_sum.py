"""Triada in ten lines: add in remainders, damage one of them, notice it.

Run:  python examples/guarded_sum.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "triada" / "app"))
from triada.rns import RNS  # noqa: E402

rns = RNS(16)                                          # numbers from 0 to 281,474,976,645,119
total = rns.add(rns.to_rns(1_250_000), rns.to_rns(730_015))
print("channels ", rns.moduli)
print("sum      ", total, "=", rns.from_rns(total), "| consistent:", rns.consistent(total))

damaged = (total[0], total[1] ^ 0b1000, *total[2:])    # one flipped bit in one channel
print("damaged  ", damaged, "=", rns.from_rns(damaged), "| consistent:", rns.consistent(damaged))

assert rns.from_rns(total) == 1_980_015 and rns.consistent(total) and not rns.consistent(damaged)
