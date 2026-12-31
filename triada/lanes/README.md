# Eights and one collector

Many independent accumulators ("eights") each sum their own part of the memory. One collector adds the partial sums on the ring 2^32 - 1. The order never changes the result, and the remainders 255, 257 and 65537 check it.

## Real computers, 27 November 2026

134 million numbers (512 MB), median of 7 runs, 1,000 of 1,000 correctness tests on each PC.

| Variant | i9-12900KF, DDR4 at 3000 MT/s | Ryzen 5 PRO 6650H, LPDDR5-6400 |
|---|---:|---:|
| One eight, fold at every step | 5.85 GB/s | 4.93 GB/s |
| One eight, fold once at the end | 7.52 GB/s | 7.77 GB/s |
| Four accumulators in one core | 9.18 GB/s | 11.64 GB/s |
| **Many eights and a collector** | **40.18 GB/s**, 84 % of the limit | **36.18 GB/s**, 35 % of the limit |
| The same with self-check | 32.93 GB/s | 13.41 GB/s |
| Tree through memory | 8.09 GB/s | 4.81 GB/s |

![Chart, Russian](charts/bench_chart_ru.png)

Both PCs give the same checksum `C4E15715`.

## Circuit

`fpga/rtl/triada_bank_reduce.v`: K eights, each with its own memory block, a collector and an optional self-check.

| Check | Result |
|---|---|
| Simulation, 10 configurations | 10,000 of 10,000 tests |
| Damaged accumulators | 2,239: 2,237 caught, 2 harmless (the error was a multiple of 2^32 - 1), 0 missed |
| Finished iCE40 cells | 1,000 of 1,000 |
| iCE40-HX8K, 8 eights, checked, pipelined | 78.7 MHz, 4,476 cells (model) |
| ECP5-85F, 16 eights, checked, pipelined | 75.0 MHz, 8,898 LUT (model) |

The simulation of the finished ECP5 cells failed because of the open cell models, the log is in `fpga/results`. Runs with 64 and 128 eights could not be routed in reasonable time. The self-check needs 3.8 times the logic, more than plain duplication.

`proofs/verify_claims.py` checks the mathematics, 11 of 11.
