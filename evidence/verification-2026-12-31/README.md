# Repeat of 2026-12-31

All parts were collected from the author's computers and run again in a fresh Linux container: 2 virtual Intel Xeon cores at 2.3 GHz, Python 3.13.18 and 3.12.3, Rust 1.100.1, Verilator 5.54, Yosys 0.70, nextpnr 0.11. The checks were run by Claude (Anthropic) at the author's request. This is a repetition of the author's own tests on another machine, not an independent review.

| Check | Result | File |
|---|---|---|
| VEER 1.1, replay against the Windows results | 6 of 6 files equal byte for byte, 128 control laws equal | |
| VEER × Triada 1.5, full verification | 28 tests, 10 of 10 files equal, 80 s | |
| Hybrid kit | 384 of 384 states, all three campaigns, 306,000 changes in Python, C++ and Rust | |
| Triada phase 0 | 12,753,484 cases, 0 mismatches | |
| Triada phase 1 | 79 tests, 21 of 21 proofs, Verilog generated again bit for bit | `triada-circuits.txt` |
| Triada core | 7 comparisons, 6 netlist comparisons, 0 mismatches, controls found | `triada-core.txt` |
| Routing for iCE40-HX8K | core 36.61 MHz, centre check 6,333 cells: equal to the report | |
| One broken cell in the iCE40 centre check | 0 of 6,863 dangerous except the "ok" cell | |
| Parallel sum in Verilog | 10,000 of 10,000; 2,237 of 2,239 faults caught, 2 harmless | |
| Virtual board | 71 of 71 | `board-regression.md` |
| Reforge | 47 tests: 46 passed, 1 skipped (needs REA) | |
| Rust core rebuilt from source | 11 tests; same output as the stored program for 4 campaigns | |
| Every sum and fault of the core | none missed by the hybrid guard, 174 s | `core-proof.json` |
| Fuzzing of the core, 60 s | 247,980 histories, 0 failures | `core-fuzz.json` |
| Rust against Python on invented files | 12,294 states, 9,004 broken files, 0 disagreements | `rust-python-cross.json` |
| Deliberate bugs in the core | 5 of 5 caught | `mutants.txt` |
| VEER on unseen cases | 86.1 % on program rules, 48.6 % on random rules | `veer-accuracy.json` |
| Price of the guards per learning step | Triada 1.17, hybrid 1.24 times the plain step | `guard-speed.json` |
| Clean room, ring arithmetic | 1,177 of 1,177 equal; builder's 113 tests pass | |
| Clean room, compiled checker | 1,751 of 1,751 equal; 215,742 further lines, 0 differences; 27 tests pass | |
| Clean room, 36 calculations in Rust | rebuilt from the stored source; 6,653 of 6,653 and 660,000 new inputs, 0 differences | `cleanroom-run-app.json` |
| Studio 2.4, unit tests | 69 of 72 on Linux, 3 need Windows or REA | |
| Time stamps of DigiCert and Sectigo | both valid | `../timestamps` |

After packing, a clean clone passed again: the full quick suite, 79 circuit tests, 71 of 71 on the virtual board and the netlist experiment with an unchanged result file.

On 2027-01-01 GitHub ran the complete quick suite on its own machine with real Docker containers: all 13 checks passed ([run](https://github.com/imidpde-hash/veer-triada/actions/runs/53055980625)).

## What needed a change to run here

- The container had no Docker service. `tools/docker` stood in for it: separate mount, network and process namespaces.
- Paths written for the author's PC were made relative. `docs/provenance.csv` lists every changed file with both checksums.
- The enumeration has a limit of 180 seconds inside Reforge. On this slow processor it was started directly.
- The lock file of the circuit tools holds checksums of Windows packages. `requirements.txt` was added for other systems.
- The first run of the circuit tests had 5 errors, because the folder `build` did not exist in a new copy. `toolchain.py` now creates it.

- Found on 2027-01-01 by the first run on GitHub: under load the local page of VEER 1.1 sometimes refused a request with "429, too many experiments" although nothing was running, because a slot stayed occupied while the answer was sent. 35 of 360 stressed test runs failed. Now only the calculation holds a slot: 0 of 360, with two new tests. No calculation was affected.
- Found on 2027-01-01 by repeated runs on GitHub: Reforge ended a container that took too long, but did not wait until Docker had really removed it. In one run the test still saw it. Reforge now asks until the container is gone, and says so if it cannot be stopped. One new test, 48 in all.

## Not repeated here

Tests on real PCs, the SAT proofs of the sieve and the centre check, the count of Miller-Rabin bases, the long core run, the fault series of the plain binary check, everything that needs Windows.
