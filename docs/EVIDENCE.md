# Evidence

Every claim of this repository with the kind of check behind it, the numbers, the file and the way to repeat it.

**Kinds of check**, strongest first:

| Kind | Meaning |
|---|---|
| Proof | A solver shows equality for every input |
| Enumeration | Every input of a limited range was tried |
| Series | Many inputs with a fixed seed. Finds frequent errors, can miss rare ones |
| Measurement | Time on a real computer |
| Model | A tool predicts it from data about the chip. Nothing was measured on a board |

The column **31 Dec** says what happened when the check was repeated on 2026-12-31 in a fresh Linux environment.

## Triada

| Claim | Kind | Numbers | Source | 31 Dec |
|---|---|---|---|---|
| The model follows its definitions | Enumeration and series | 16 checks, 12,753,484 cases, 0 mismatches | [phase0-report](../triada/artifacts/phase0-report.md) | same count, 0 mismatches |
| Nine circuit blocks equal the model | Series | 4,066,542 comparisons, 0 mismatches; 18 netlists | [phase1-report](../triada/artifacts/phase1-report.md) | same |
| Seven of nine blocks equal the formula for all inputs | Proof | 21 of 21 SAT proofs, 2 of 2 control errors refuted | same | same |
| The sieve is correct link by link | Proof and enumeration | 72 links by SAT, 11 by trying all inputs | [sieve proof](../triada/artifacts/sieve-proof-report.md), [enumeration](../triada/artifacts/sieve-exhaustive-report.md) | not repeated |
| The centre check equals its definition | Proof | released Verilog, all inputs | [centre proof](../triada/artifacts/center-proof-report.md) | not repeated |
| The sequential core equals the model step by step | Series | 21,745,931 cycles in the long run | [core-report](../triada/artifacts/core-report.md) | normal run: 0 mismatches |
| Miller-Rabin bases 2, 7, 61 suffice below 2^32 | Enumeration | 1,607,244,637 odd composite numbers | [science assessment](../triada/artifacts/science-assessment.md) | not repeated |
| One broken cell of the finished check circuit does not let a wrong answer through | Enumeration of cells | iCE40: 0 of 6,863, gates: 0 of 14,033, except the cell that outputs "ok". A binary check alone: 23 to 47 % dangerous | [fault injection](../triada/artifacts/fault-injection.md) | Triada on iCE40: same |
| The core fits a real FPGA family | Model | 36.61 MHz, 990 cells of iCE40-HX8K | [pnr-report](../triada/artifacts/pnr-report.md) | 36.61 MHz |
| Folding needs less logic than the direct formula | Model | 54 LUT against 693, both proven equal | [bench-area](../triada/artifacts/bench-area.md) | not repeated in full |
| The netlist was taken apart again | Analysis | LUT, carry and depth of 12 designs | [netlist report](../triada/artifacts/netlist-re-report.md) | see `labs/netlist` |
| The virtual board runs the same programs | Series | 71 of 71 tests | [regression](../board/artifacts/regress-report.md) | 71 of 71 |

## Eights and a collector (parallel sums)

| Claim | Kind | Numbers | Source | 31 Dec |
|---|---|---|---|---|
| Every arrangement gives the same sum | Series on two real PCs | 1,000 of 1,000 on each; same checksum C4E15715 for 134 million numbers | [bench results](../triada/lanes/bench/results) | needs the PCs |
| Many eights use almost all of the memory speed | Measurement | 40.2 GB/s of 48 on DDR4 (84 %); 36.2 of 102.4 on LPDDR5 (35 %) | same | needs the PCs |
| The Verilog bank circuit is right | Series | 10 configurations, 10,000 of 10,000 | [Verilator](../triada/lanes/fpga/results/verilator_1000_tests.txt) | 10,000 of 10,000 |
| Its self-check sees damaged accumulators | Series | 2,239 faults: 2,237 caught, 2 harmless, 0 missed | same | same numbers |
| The finished iCE40 netlist is right | Series | 1,000 of 1,000 | [gate level](../triada/lanes/fpga/results/gate_level_1000_tests.txt) | 1,000 of 1,000 |
| Clock of eight checked lanes | Model | 78.7 MHz pipelined, 48.5 without | [routing](../triada/lanes/fpga/results/pnr_summary.csv) | 73.9 and 47.7 with another tool version and seed |
| The mathematics of the check | Enumeration and algebra | 11 of 11 | [verify_claims.py](../triada/lanes/proofs/verify_claims.py) | 11 of 11 |

## VEER

| Claim | Kind | Numbers | Source | 31 Dec |
|---|---|---|---|---|
| Learns a complete hidden law | Series | 183 of 183 runs forecast perfectly, 181 found all 32 bits, 15.3 ticks on average | [research](../veer/reports/research.md) | same files |
| Repeats to the last bit | Measurement on 3 PCs and Linux | 6 of 6 files equal | [devices](../veer/reports/devices.json) | 6 of 6, Python 3.13 |
| Guesses unseen inputs of program-like rules | Series | leader 86 % with the counting grammar, most common answer 65.5 % | [Reforge README](../reforge/README.md) | 86.1 % |
| Does not invent order in noise | Series | random rules: 48.6 % | same | 48.6 % |
| Direct search is as good or better | Series | 128 laws: search 817, swarm 752, table 501 of 1,024 | [control](../veer/reports/control.json) | same |

## VEER × Triada

| Claim | Kind | Numbers | Source | 31 Dec |
|---|---|---|---|---|
| Any single wrong remainder is seen (n = 4) | Enumeration | 306,000 changes, 0 missed, 0 false alarms | [stand report](../stand/REPORT.md) | same |
| One fault does not change learning | Series | 128 of 128 runs restored; without a check 15 of 96 stay the same | same | 10 of 10 files equal |
| A range check is not enough for wide sums | Series | 1,440 faults: 121 missed by the range check, 0 by Triada | [wide](../stand/WIDE.md) | same |
| The recount closes the remaining gap | Series | 384 of 384 consistent changes, 384 of 384 wrong operands; Triada alone keeps 35 and 69 runs intact | [hybrid](../hybrid/README.md) | same |
| Core in Rust, every sum up to 4,079 | Enumeration | 8,325,240 sums; 624,393,000 single faults; 516,034,320 corrupted words; 140,454,000 strength faults; none missed by the hybrid guard | [core-proof](../evidence/verification-2026-12-31/core-proof.json) | same numbers, 174 s |
| Rust, Python and C++ agree | Series | 384 of 384 complete states; 0 disagreements on broken input files | same | 12,294 states, 9,004 broken files, 0 disagreements |
| The checks themselves can fail | Mutation | 5 of 5 deliberate bugs caught | [mutants](../evidence/verification-2026-12-31/mutants.txt) | 5 of 5 |
| Real sensors: occupancy of an office | Series | 9,685 of 9,752 minutes right, equal to one light threshold | [sensors](../stand/results/sensors.json) | same |

## Reforge

| Claim | Kind | Numbers | Source | 31 Dec |
|---|---|---|---|---|
| Ring arithmetic rebuilt from a specification | Series | 1,177 recorded, 2,720 invented inputs, 0 differences; no copied run of code | [run-ring](../reforge/out/run-ring) | 1,177 of 1,177 |
| A compiled program rebuilt without its source | Series | 1,751 recorded cases, 215,657 further lines, 6 of 6 planted bugs caught | [run-audit](../reforge/out/run-audit) | 1,751 of 1,751; 215,742 lines, 0 differences |
| 36 calculations moved from Python to Rust | Series | 6,653 recorded, 384,000 invented, 8 of 8 planted bugs caught | [run-app](../reforge/out/run-app) | 6,653 of 6,653; 660,000 new inputs, 0 differences |
| Lost functions restored from traces | Series | 6 of 9 behave the same; 5 of 9 when inputs outside the documented range are counted | [decision log](../reforge/.10x/decisions/engineering-manager/veer-first.md) | not repeated |
| VEER reads the cells of a finished netlist | Proof | 7 blocks, 703 cells, 7 of 7 proven equal, 7 of 7 sabotaged copies refuted | [`labs/netlist`](../labs/netlist) | new on this day |

Equality of a rebuilt program is shown on the inputs that were tried. It is not a proof for every input.
