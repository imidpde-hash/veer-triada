# Notes of team A (must not cross the barrier)

Paths are relative to `examples/triada_app`. Units are numbered in `units.json`.

## How it works
- U01-U10 word arithmetic: `triada/ring.py` 16-71. All-ones is folded to 0 only in `norm` (24-28), so add, neg, sub, rot follow the flag; ctz, sign, encode, decode, residue do not.
- U11, U12 `ring.py` 74-99; U23 `triada/sieve.py` 78-81 (any text but "neg" takes the first form).
- U13-U19 `triada/rns.py` 121-163. The loop at 132-138 always ends at n+1 (even n) or n+2 (odd n); checked for n = 2..124. `zip` cuts lists short, therefore missing entries act as 0 in the reconstruction. The test at 158-163 uses the product of all four channels (over 128 bits for large n); the spec gives the equal form "remainder of the rebuilt number against the fourth entry".
- U20-U22 `sieve.py` 16-47. For a composite p the loop never starts to reduce unless 2^(p-1) = 1 mod p, so the result is p-1.
- U24-U26 `sieve.py` 57-102. Plan and routes only save work; the answer depends on the covered primes alone.
- U27-U30 `triada/timing.py` 8-43. Line 42 uses the built-in sum, which on Python 3.12 (the container) adds real numbers with Neumaier compensation. On 3.11 and older the last bit of `total` can differ.
- U31-U33 `triada_rtl/gatesim.py` 51-70. U34-U36 `triada/verify.py` 55-78.

## Skipped (6)
`triada_rtl.blocks._residue_width` and `triada_rtl.sieve_proof` `div_spec`, `residue_spec`, `residue_wsum_spec`, `div_inv_spec`, `select_spec`.
Their modules import `amaranth` (`blocks.py` 8-10, `sieve_proof.py` 21-24), which the container image python:3.12-slim lacks, and it has no network. Tried with one unit of each module: ModuleNotFoundError, whole run stops.
Read from source only: `_residue_width` (`blocks.py` 85-86) is the bit length of modulus - 1. The five others (`sieve_proof.py` 96-151) give Verilog source text, not a calculated answer; four of them hold a small calculation (modulus, weights, inverse mod 2^32, bit mask) inside that text.

## Limits and uncertainties
- Bit planes in U33 are limited to 0 and up. For a negative plane the original formats a minus sign into the text (`gatesim.py` 69-70) and gives refusals or odd values; left out in the spec.
- Real inputs are always real numbers, finite, 0 to 1e6 for the bit time. A whole number there would give whole-number answers in the original.
- Facts for the yes/no units are computed in `generate.py` from the inputs only. For U18 a single fact "fourth remainder agrees" would be the answer itself, so it is split into a low and a high half. For U07 the answer is one bit; the two other facts only show that nothing else matters.
- `model.py` was written from the spec text by the same person who read the source, so it tests the text but is not an independent reading.
