# Triada

Integer arithmetic on a ring and in remainders, with a channel that notices errors. Idea: Imre Mindak, recorded on 2026-10-29. In plain Russian: [SIMPLE.md](SIMPLE.md). Exact contracts: [SPEC.md](SPEC.md).

![How Triada checks a sum](../docs/img/triada.en.svg)

## Four parts

1. **Ring 2^n - 1.** The carry goes back to the lowest bit, a minus is an inversion, a rotation multiplies by a power of two. The double zero of this arithmetic is merged into one. Without that, Kilburn's program from 1948 never stops for N = 64.
2. **Three channels** 2^n - 1, 2^n, 2^n + 1 that add and multiply without waiting for each other, plus a redundant channel.
3. **Fold sieve.** One pass tells whether a number is divisible by any of 47 primes, like the digit-sum rule for 9 and 11.
4. **Centre check.** An answer counts only if the binary path and all remainder paths agree.

## Folders

| Folder | Content |
|---|---|
| `app/triada` | the model, only the Python standard library |
| `app/triada_rtl` | circuits in Amaranth, synthesis, own netlist simulators, SAT proofs, routing, fault injection |
| `artifacts` | reports, measured data, generated Verilog with checksums |
| `lanes` | many "eights" and one collector: tests on real PCs and an FPGA design with memory banks |
| `cpu-stand` | the same instruction set in C and JavaScript, to compare speed honestly |
| `js` | a small port for web projects |

## Phases

| Phase | Question | State |
|---|---|---|
| 0 | Is the arithmetic right? | done, 12,753,484 cases |
| 1 | Is the circuit the same as the arithmetic? | done, 7 of 9 blocks proven, core simulated and routed |
| 2 | What does a real board do? | open, see [ROADMAP](../docs/ROADMAP.md) |
