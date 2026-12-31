# VEER as the base of Reforge

What this project is (owner, 2026-12-23): Fatality Skill, a reverse-engineering skill. It must be as
protected and as well thought out as possible, do the complete job, understand how a program works,
restore missing code and deliver a finished result. The Triada code in `examples/triada_app` is only
practice material; it is not the product and not "the Triada app".

Owner's decisions (voice, 2026-12-23)
- The architecture must rest on VEER.
- Large programs: take only their logic and calculations, rebuild them in Rust, with VEER for yes/no
  decisions, Triada for sums, and the clean room kept (later the same day; replaces "no large programs").
- The daily 03:00 run is switched off; the skill works as before and the owner supervises it. No extra
  hard rules (later the same day).

Today VEER is an optional helper in stage 3. My reading of "rest on VEER" (the owner can correct it):
every yes/no decision found in a target goes through VEER, guarded by Triada, and is confirmed on the
target. Everything else (text, sums, formats) stays with the spec, oracle and fuzzer, because VEER
learns only rules with at most five yes/no inputs and one yes/no output.

## Tasks, in order. Do them with the owner present; tick one only when its check has passed.
- [ ] C1 Try the installed plugin in a fresh session: the skill and both agents (`reforge-analyst`,
  `reforge-builder`) must be available. During run 2 the agents vanished from the session: find out why.
  First half done 2026-12-25: skill and both agents are there in a new session. Why they vanished is unknown.
- [x] C2 Run the rebuilt audit program on Linux in a container without network: its own tests pass
  (`out/run-audit/build`), and `harness/bulk.py` shows no disagreement with the original. Done 2026-12-25.
- [x] C3 `reforge logic` (survey, observe, decide, build, prove; `rebuild/host` = Rust base with the wide
  Triada guard) and its first run on `examples/triada_app` in `out/run-app/`. Done 2026-12-23, see the log.
- [x] C4 (after C3) Show the confirmed VEER rules in `report.html`, and make `logic` a fixed part of
  stage 3 in `skills/reforge/SKILL.md`. Check: barrier passes, unit tests pass.
  First half done 2026-12-28: `logic decide` shows the confirmed rules in `report.html`; 47 of 47 tests pass in the
  project. Second half dropped by the owner 2026-12-28: no new fixed rule, `logic` stays optional.
- [x] C5 One complete run on another program with VEER as the first analysis step.
  The owner chooses the target and approves the spec: stop and ask.
- [x] C6 Restore missing code: a part is gone, but its callers, tests, records or a compiled copy remain.
  Collect what those prove, let VEER learn yes/no rules, write a spec with each statement marked
  proven / likely / unknown, rebuild through the clean room, then run it inside the original program.
  Check: remove known functions from practice code, restore them without looking at the original, and
  count how many behave the same on inputs that were not used for restoring. Guesses are never shown as fact.
  Done 2026-12-25: 6 of 9 behave the same, see the log.

- [x] C7 Barrier gap: a spec heading can repeat an original name as normal words ("Order of two" for
  `order_of_two`, "Largest proper divisor by trial"), and the builder then picks the same name. The barrier
  should warn when the words of an original name appear together in a spec. Done 2026-12-25: `barrier` lists them
  under `warnings`; a warning does not close the barrier. On the `out/run-app` spec it finds both known names and
  four more; on `run-ring` none.

## Log
- 2026-12-23 C3: tool built and shown on the demo. Practice run: spec for 36 calculations, 6,653 cases, barrier
  passed, 2 VEER rules confirmed. Waiting for the owner's approval of the spec; nothing in `build/` yet.
- 2026-12-23 C3: owner approved the spec; builder at work. Open questions answered by offline tests in
  `out/run-app/analysis/questions.md`; one wanted difference: U33 refuses negative planes.
- 2026-12-23 C3 done: 0 disagreements on 6,653 recorded and 2 x 192,000 varied inputs; 8/8 planted bugs
  caught (two had to be rewritten first, the linter had rejected them). Longest shared token run with the
  original: 8 (`if spf [ j ] == j`). Two function names match the original, both from spec headings (C7).
- 2026-12-25 C2 done, twice, in a container without network: own tests 27 of 27; 216,166 and 215,980 result lines
  without a disagreement; a deliberately broken copy was caught.
- 2026-12-25 C1: Claude Code loads the skill from this folder, not from its copy under `plugins/cache` (seen in the
  base directory of the loaded skill; `claude plugin list --json` calls it `readFromFolder`). An edit here is live in
  the next session.
- 2026-12-25 C6: nine functions removed from a copy of the practice code, restored from tests, callers, 24 records and
  one compiled copy. All 57 program tests pass again. Comparison fixed before the work: 6 of 9 equal on new inputs (two
  seeds). Not equal: `center_check` (names and number of the residue checks; same verdict in 20,000 of 20,000 cases at
  width 16), `nuclear_trigger_budget` (its optional inputs left no trace; the spec wrongly called "no input" proven),
  `consistent` with redundancy off (the original refuses, the spec marked this unknown).
- 2026-12-25 C6, found afterwards: the comparison had no odd composite inputs for `order_of_two`. Of the 9,999
  odd numbers from 3 to 19,999 it differs on 7,702: the original is documented for primes only and gives p - 1 style
  values there (9 gives 8), the restored one gives the true order (6). Counting those inputs too: 5 of 9.
- 2026-12-25 C6: VEER got two small rules from the evidence, neither confirmed, so neither was used as fact.
- 2026-12-25 C5: 25 text and number functions of the owner's `advisor-harness` rebuilt in Rust from the approved spec
  (155 statements, 163 examples; 25 yes/no decisions, every combination seen). Recorded cases: 3,606 of 3,607 equal; the
  one difference is a row object that is null in U22. Locked hidden comparison: 21 of 25 units equal on 2 x 50,000 inputs.
  The other four: U23 to U25 refuse numbers above 64 bits, as the approved spec says; U01 refused because the
  comparison gave it an object where the spec wants a list. With both corrected (made afterwards): 288,296 inputs, no
  difference. The comparison had caught 25 of 25 planted bugs before the build.
- 2026-12-25 C5, found in Reforge: `logic` read answers with `splitlines` and broke on U+2028 (fixed in the
  project 2026-12-25, with a test); `learn` could print a formula that does not fit next to `confirmed` (fixed in the
  project 2026-12-25, with a test); `fuzz` does not vary text; a half character in a call ends the rebuilt program.
  Added 2026-12-28: the first U+2028 fix covered only the answers in `logic`. The ledger, the case files and the
  file reader (`binary.py`) had the same error; all are fixed in the project since 2026-12-28, with tests. `fuzz` varies
  text since the same day. Still open: `examples/triada_app/testlog.py` (teaching material).
  Fixed in the project 2026-12-28, with tests: a half character, or a whole number above 128 bits, in a call no longer
  ends the rebuilt program. That call is refused and the next one is answered. Programs built before that day still
  stop until they are built again. Nesting deeper than 64 and `NaN` still end the program.
