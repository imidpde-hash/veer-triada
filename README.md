# VEER × Triada: learning that checks its own arithmetic

**A small learner whose rules you can read, an arithmetic that notices its own faults, and a workshop that rebuilds software from evidence.**

[![checks](https://github.com/imidpde-hash/veer-triada/actions/workflows/checks.yml/badge.svg)](https://github.com/imidpde-hash/veer-triada/actions/workflows/checks.yml)

Idea and project: **Imre Mindak** · Apache License 2.0 · [Authorship and time stamps](AUTHORSHIP.md) · [Русская версия](README.ru.md)

## What it is

| Part | What it does alone | Where |
|---|---|---|
| **VEER** (Russian "fan": many possible worlds unfold from one observation) | 64 small programs compete to explain yes/no observations. The result is one readable rule, repeatable to the last bit, with a list of cases it has never seen. | [`veer/`](veer) |
| **Triada** | Arithmetic in remainders and on a ring without long carries. A redundant channel notices a damaged result. Exists as a model, as Verilog and as a routed chip design. | [`triada/`](triada) |
| **VEER × Triada** | Triada guards the sum that decides which programs survive. An independent recount guards Triada. | [`stand/`](stand), [`hybrid/`](hybrid) |
| **Reforge** | Takes a program apart, writes a specification, rebuilds it in a clean room and compares both versions. Uses both of the above. | [`reforge/`](reforge) |

## Why it exists

It began with a question about the first stored-program computer, the Manchester Baby of 1948: what if a machine counted in circles instead of one step after another? From there the question grew: can a machine learn a rule, show it to a person, and notice when its own calculation went wrong?

Most learning systems give an answer without a reason, and most programs trust every sum. This project tries the opposite on a small scale: every rule can be read, every step can be replayed, and a damaged calculation stops instead of deciding.

![VEER and Triada together](docs/img/together.en.svg)

## How useful is it?

| If you are | What you can use today | Maturity |
|---|---|---|
| a **student or teacher** | a complete, small example of residue arithmetic, SAT proofs, fault injection and FPGA flow, from the idea to the routed netlist | ready |
| **maintaining old code** | Reforge: list the logic of a Python program, fuzz an old version against a new one, move calculations to Rust with guarded sums | works on three recorded programs, not yet on a customer's |
| working on **reliability** | a tested recipe for checking the few sums that decide something, with its cost and its blind spots measured | works in software; hardware benefit unknown |
| analysing **sensors or switches** | a readable rule from up to five yes/no signals, and the exact cases to test next | works; a simple threshold may be just as good, so compare |
| a **researcher** | fixed seeds, raw results, negative results and byte-for-byte replays that you can attack | ready |

It is **not** a replacement for a neural network, not a faster processor and not a certified safety system. The individual methods are known. The contribution is their combination, tested in detail and written down with its failures: [LIMITS](docs/LIMITS.md).

## How to use it

Python 3.11 or newer, no packages.

```bash
git clone https://github.com/imidpde-hash/veer-triada && cd veer-triada
```

**1. Learn a rule from your own observations.** [`examples/door.jsonl`](examples/door.jsonl) holds seven of eight cases of a door: badge, daytime, guard present.

```bash
export PYTHONPATH=reforge/engine
python -m reforge learn examples/door.jsonl
```

```
"formula": "(a AND (b XOR c))",   "confirmed": false,
"unknown_cases": [{"in": [1, 1, 1], "swarm_vote": 1, "leader": 0, "all_agree": false}]
```

VEER found a rule that fits, says that it is not confirmed, and names the one case to try: badge, daytime and guard together. Add the line `{"in": [1, 1, 1], "out": 1}`, run it again, and the answer becomes `(a AND (b OR c))`, confirmed.

**2. Guard a sum.** [`examples/guarded_sum.py`](examples/guarded_sum.py) adds in remainders, flips one bit and notices it:

```bash
python examples/guarded_sum.py
```

**3. Look inside a program, compare two versions.**

```bash
python -m reforge analyze path/to/your/code out/report        # reads the code, runs nothing, writes report.html
python -m reforge fuzz old.py new.py cases.jsonl --seconds 30  # RUNS both, looks for an input where they differ
```

Both programs read one JSON value from the input and print one, see [`reforge/examples/demo`](reforge/examples/demo). Reforge is also a Claude Code plugin with an analyst and a builder agent: [`reforge/README.md`](reforge/README.md).

**4. Open the laboratory.** `cd stand && python -B app.py`, then http://127.0.0.1:8766 (Russian). You can switch the guard off and watch the swarm go wrong.

**5. Check everything.** `bash tools/verify.sh` takes about half a minute. Circuits, proofs and full replays: [REPRODUCE](docs/REPRODUCE.md).

## The idea in one picture

One remainder is damaged for one moment while VEER is learning. With an ordinary range check the wrong sum is accepted, another program wins, and the forecast falls apart. Triada refuses the sum, repeats it once, and the learning run stays exactly the same.

![One damaged remainder, 512 cells](docs/img/demo-512.en.svg)

## How each part works

![How VEER learns](docs/img/veer.en.svg)
![How Triada checks a sum](docs/img/triada.en.svg)
![Reforge, a clean room for code](docs/img/reforge.en.svg)

The lab pages run locally in a browser, in Russian. Left: what one consistent corruption does to the swarm. Right: VEER after a single tick, two inputs still unknown.

<p><img src="hybrid/results/desktop.png" width="49%" alt="VEER x Triada report page: 64 worlds over 12 ticks after a consistent corruption"> <img src="veer/review/one.png" width="49%" alt="VEER 1.1 lab after one tick"></p>

## What has been shown

![What stands behind each claim](docs/img/evidence.en.svg)

| Result | Numbers | Source |
|---|---|---|
| Triada model against definitions | 12,753,484 cases, 0 mismatches | [phase 0](triada/artifacts/phase0-report.md) |
| Triada circuit against the model | 4,066,542 comparisons, 0 mismatches; 21 of 21 SAT proofs for 7 of 9 blocks | [phase 1](triada/artifacts/phase1-report.md) |
| Sequential core | 21,745,931 cycles equal to the model | [core](triada/artifacts/core-report.md) |
| Finished iCE40 netlist with one broken cell at a time | 0 of 6,863 cells dangerous except the cell that outputs "ok"; an ordinary binary check has 23 to 47 % | [fault injection](triada/artifacts/fault-injection.md) |
| Eights and a collector on two real PCs | 1,000 of 1,000 tests on each; up to 40.2 GB/s on DDR4, 84 % of the theoretical limit | [lanes](triada/lanes) |
| VEER on three PCs and in Linux | all result files identical byte for byte | [devices](veer/reports/devices.json) |
| Guarded core, every possible sum | 624,393,000 single faults and 516,034,320 corrupted words, none missed by the hybrid guard | [proof](evidence/verification-2026-12-31/core-proof.json) |
| Faults during learning | 1,440 of 1,440 runs restored; the range check missed 121 | [stand report](stand/REPORT.md) |
| Reforge clean-room runs | 3 programs, 9,581 recorded cases, 0 differences | [runs](reforge/out) |

![What each guard catches](docs/img/guards.en.svg)

The complete list with commands is in [EVIDENCE](docs/EVIDENCE.md). On 2026-12-31 the main results were repeated in a fresh Linux environment, see [verification](evidence/verification-2026-12-31).

## What has not been shown

These points matter as much as the results. Details: [LIMITS](docs/LIMITS.md).

- No physical FPGA board or chip has been measured. Clock rates come from the place-and-route model of the tool.
- A normal processor runs the same program about 12 times faster than the small sequential core on iCE40.
- VEER does not beat direct search in its own catalogue, and on one real sensor data set it only equals a simple light threshold.
- Triada costs time: about 57 % more in Python, about 1.2 times the learning step in Rust.
- The building blocks (residue number systems, ones' complement, evolutionary search) are known. The work here is a specific combination, tested in detail.
- No outside review yet.

## Where it can go

![Where this can lead](docs/img/future.en.svg)

The steps, the conditions and the points where a lane would be stopped are in the [ROADMAP](docs/ROADMAP.md).

## Repository map

```
veer/       VEER 1.1: engine, local web page, 45 tests, reports
stand/      VEER × Triada 1.5: fault injection, drift, sensors, 512-cell series, 28 tests
hybrid/     the same core in Python, Rust and C++ with an independent recount
triada/     model, circuits (Amaranth, Verilog), SAT proofs, chip routing, CPU and memory tests
board/      virtual board: SystemVerilog simulated with Verilator, 71 regression tests
reforge/    Reforge plugin: engine, lab, Rust base, three recorded clean-room runs, 48 tests
labs/       new experiment: VEER reads the cells of a finished iCE40 netlist
studio/     what the desktop product SemmiCore Reforge does (no source here)
skills/     two agent skills for replays and sensor pilots
evidence/   results from other PCs, time stamps, repeat of 2026-12-31
examples/   the two starter examples above
docs/       evidence, limits, roadmap, reproduction, figures, provenance of every file
```

## Take part

Please try to break it. The most useful contributions are a counterexample to a claim in [EVIDENCE](docs/EVIDENCE.md), a measurement on a real FPGA board or an ARM processor, a hint to earlier work that should be named, and a program that Reforge handles badly. See [CONTRIBUTING](CONTRIBUTING.md).

## Rights

Copyright 2026-2027 Imre Mindak. [Apache License 2.0](LICENSE): you may use, change and share the work, also commercially, if you keep the licence and the [NOTICE](NOTICE). Third-party parts are listed in [THIRD_PARTY](THIRD_PARTY.md). This is research software without warranty.
