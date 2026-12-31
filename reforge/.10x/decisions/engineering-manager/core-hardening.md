# Next phase: Fatality Skill (Reforge), 2026-12-23

Team: Imre (owner, decides) + Claude sessions and agents. Rhythm: one phase at a time; nothing
counts as done until it's measured against today's baseline.

## Baseline (measured 2026-12-23, `python -m reforge lab …`)
| What | Today |
|---|---|
| Hybrid guard cost per learning step | 2.38x plain (Triada alone ~1.01-1.10x) |
| Guarded operations in VEER | 1: the score sum before selection |
| Proof | all sums, 624 M single faults, 516 M corrupted words, 8.3 M wrong operands |
| Deliberate bugs caught | 3 of 3 (proof 2, fuzzer 1) |
| VEER, unseen cases, rules from programs | 77-79 % (most-common-answer baseline 65.5 %) |
| VEER, counting rules (all on, exactly one, divisible by 3) | often below the baseline |
| Rust vs Python | identical learning; disagree on 3 kinds of malformed input |

## Root causes
1. **Slow hybrid:** the independent recount rescans every observation for every world (64 x 512 per step).
2. **Narrow guard:** the strength update, the selection order and the crystal lock are not checked.
   One wrong strength value can change which world survives, just like a wrong sum.
3. **VEER weak on counting:** its formula language has AND/OR/XOR/IF/MAJ of 3, but no
   "at least k of n" or "exactly k". It can't express those rules compactly, so it guesses.
4. **Disagreeing input readers:** the Python and Rust readers in the copied kit accept different text.

## Phase A (recommended): faster and wider guard, better VEER, in the core
| # | Task | Size | Done when |
|---|---|---|---|
| A1 | Make the copy of the kit Reforge's own code: new manifest, drive D untouched | S, 0.5 h | `hybrid status` checks the new manifest |
| A2 | Recount through a different but cheap route: bit masks per world against the remembered table, computed once per step | M, 2-4 h | hybrid ≤ 1.3x plain; proof, fuzz, 3 old bugs still caught |
| A3 | Guard the strength update and the selection order the same way (Triada word + independent recount) | M, 3-5 h | new deliberate bugs in those places are caught; proof extended |
| A4 | Add "at least k of n" and "exactly k" to VEER's formulas in Rust and Python | M, 3-6 h | counting rules ≥ the baseline; program rules ≥ 82 %; random rules stay ~50 % |
| A5 | One input reader rule for both languages | S, 1 h | `lab cross`: 0 disagreements |
| A6 | Re-measure everything, update README numbers | S, 1 h | table above refilled |

Estimate: 1.5-3 days of agent work. Each task changes Rust and Python together; the lab must
stay green after each.

## Phase B: product
B1 install the plugin (done 2026-12-23); B2 second clean-room run on a compiled program (done
2026-12-23, `out/run-audit/`: 1,751 of 1,751 cases identical, no fuzz disagreement);
B3 dropped on 2026-12-23: the owner supervises the runs in person.

## Options considered
- **A first (recommended):** it fixes the measured weak points and is what the owner asked for.
  Risk: the core drifts from drive D; contained by A1 and by the lab.
- **B first:** the skill is usable sooner, but it ships with the 2.4x cost and the counting weakness.
- **Observe:** install and use it on real targets first, fix what hurts. Cheapest, but slowest to improve.

## Success metrics
Hybrid ≤ 1.3x; zero missed deliberate bugs (old 3 + new); program rules ≥ 82 % with no rule type
below the most-common answer by more than 5 points; Rust = Python on all fuzzed input.

## Result of Phase A (2026-12-23)
Met: hybrid 1.21-1.31x (target 1.3x); program rules 86 % (target 82 %); Rust = Python on all fuzzed
input; 5 of 5 deliberate bugs caught. Not met: three rule types stay more than 5 points below the
most-common-answer baseline (two-bit equal, divisible by 3, enable-and-not-fault).
