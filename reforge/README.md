# Reforge

Take a thing apart, describe what it does, build a better one, and prove the behaviour.

```mermaid
flowchart LR
  T[Target] --> A[Analyst: atoms, notes] --> S[spec.json] --> B{Leak check + your review}
  B --> D[Design] --> C[Builder] --> O{Oracle: same cases} --> R[Release]
  T -. run side by side .-> O
  T -. yes/no observations .-> V
  subgraph H[hybrid: VEER 1.5 x Triada, Rust and Python side by side]
    V[64 worlds] --> X[Triada checks the score] --> K[recount from observations] --> V
  end
  H -. rule and open cases .-> S
```

## Where your work is used
| Source | Used for |
|---|---|
| VEER 1.5 x Triada x Rust kit (`trace-kit`, unchanged) | `hybrid/`: finds rules, checks its own arithmetic, replays recorded faults |
| Triada `rns.py` | `hybrid/triada`: also used for the check form and `selftest` |
| Your clean-room paper (infographic PDF) | Two agents, barrier, black-box oracle, ledger, FBS spec, TRIZ step |
| Your recorded 248 + 16 case | Test and the check form on the report page |
| `rea-work` rules | Secrets never opened, static analysis, evidence recorded |
| `rea/` (REA 6.8.0, third-party, MIT) | Reads compiled files; called where it stands, not bundled |

Python is parsed exactly. Rust, C/C++, Go, Java, C#, Kotlin, Swift, JavaScript/TypeScript and Verilog
are read with patterns (functions, types, names), which can miss unusual code. Windows and Linux
programs, zip, WebAssembly and SQLite files go through REA with `--deep` or `inspect`.

## Run (PowerShell, from this folder)
    $env:PYTHONPATH = "$PWD\engine"; $env:PYTHONDONTWRITEBYTECODE = 1
    python -m unittest discover -s tests
    python -m reforge selftest
    python -m reforge learn examples\demo\observations.jsonl --save out\before.json
    python -m reforge regress out\before.json out\after.json
    python -m reforge hybrid status     # the kit still matches the original copy
    python -m reforge hybrid replay     # your 248 + 16 case, both languages
    python -m reforge hybrid verify     # your complete verify.py
    python -m reforge hybrid build      # rebuild the Rust core from source
    python -m reforge analyze examples\triada_app out\triada
    python -m reforge analyze <folder> out\name --deep   # compiled files too
    python -m reforge inspect <program.exe>
    python -m reforge serve out\triada
    python -m reforge distance <original.py> <rebuilt.py> --spec spec.json   # proof the code was not copied
    python -m reforge fuzz <original> <rebuilt> cases.jsonl --seconds 30    # invent inputs until they disagree
    python -m reforge lab prove      # every possible sum and fault of the core, checked one by one
    python -m reforge lab fuzz       # random learning histories with errors, Rust core
    python -m reforge lab cross      # Rust against Python on invented observation files
    python -m reforge lab speed      # what each guard costs
    python -m reforge lab accuracy   # how often VEER guesses unseen cases right

## Measured on 2026-12-23, after Phase A (i9-12900KF, Docker on Windows)
Phase A changed Reforge's own copy of the core (`hybrid/`). The original copy is kept as
`hybrid.origin.sha256` and `hybrid.origin.bin`; your 1.5 stand and its numbers stay valid, because the
old modes still give byte-identical output and your `verify.py` passes unchanged.

| What | Before Phase A | After |
|---|---|---|
| Full (hybrid) guard, cost per learning step | 2.4x plain, about 55 µs | 1.2-1.3x plain, about 20 µs |
| Triada guard alone | 1.01-1.10x | 1.14-1.23x (it now also checks the strength update) |
| One checked sum | 33 ns | 16 ns |
| Guarded operations | the score sum | score sum, strength update, selection order |
| Deliberate bugs caught | 3 of 3 | 5 of 5 (proof 3, fuzzer 4; both are needed) |
| VEER, unseen cases, rules from programs | 79 % (leader) | 86 % (leader), with the counting mode |
| VEER, random rules | 48.6 % | 48.6 % (no overfitting) |
| Rust vs Python on broken input files | 16 kinds of disagreement | 0 |

- **Proof by complete enumeration:** all 8.3 M correct sums accepted; 624 M single-channel faults,
  516 M corrupted words and 8.3 M wrong operands all caught by the hybrid guard (Triada alone misses
  the wrong operands and 16.6 M of the corrupted words); 140 M strength-update faults all caught.
- **Faster recount, still independent:** it uses its own tally built in a separate pass, turned into
  bit planes, and the witness table as masks. A deliberate bug that makes the recount reuse the main
  count is caught by the fuzzer through a new attack: the main count off by one.
- **New "counting" mode for VEER** adds "at least k of a..e" and "exactly k" as proposals. `learn` uses
  it by default; `extended` stays available and is what your stored evidence was made with.
  Majority, "at least two" and "exactly one" went from about 61 % to 100 %.
- **Still below "always give the most common answer"** with the counting mode: two-bit equal (56 vs
  73 %), divisible by 3 (47-53 vs 78 %), enable-and-not-fault (84 vs 91 %). For these, trust a VEER
  guess only after testing it on the target.
- **One input-reading rule:** both languages accept lines ending in `\n` or `\r\n` and plain digits
  only; a `+` sign, a vertical tab or a bare `\r` is refused by both.

## First full clean-room run: Triada `ring.py` (2026-12-23)
`out/run-ring/`: the analyst agent wrote a spec (76 examples, barrier passed) and 1,177 cases; a
fresh builder agent wrote `ring_new.py` from the spec alone (113 own tests). Result: all 1,177 cases
identical, about 2,700 invented inputs with no disagreement, no copied code run and no shared internal
names. Not covered: behaviour outside the harness limits (n above 64, huge numbers), which the spec
excludes on purpose. The spec gate was passed by Claude for this test on your own code, not by you.

## Second clean-room run: a compiled program (2026-12-23)
`out/run-audit/`: target is the `audit` mode of `hybrid.origin.bin`, run only in a container without
network. The analyst worked from the binary (spec with 34 examples, 1,751 cases), the owner approved
the spec, and a fresh builder wrote `audit_new.py` from it (27 own tests). Output bytes, error text and
exit code were compared: all 1,751 cases identical; 2,144 fuzz inputs and about 215,000 more result
lines (`harness/bulk.py`) without a disagreement; 6 of 6 bugs planted in the rebuild were caught.
Similarity: no shared internal names or copied run against `triada.rs` (longest shared run: the list
`15, 16, 17, 31`); shape 0.052 against `rns.py`. Limits: the name check of the barrier is blind for a
stripped binary; the rule that the agents stay in their folder is an instruction, not a lock; the
rebuild was tested on Windows and, on 2026-12-25, on Linux in a container without network (27 own
tests, about 432,000 result lines, no disagreement); other arguments, very long lines and a closed output are excluded.

## Large programs: `reforge logic`
Takes only the logic and calculations out of a Python program, has them rebuilt in Rust through the
clean room, and compares both versions in offline containers. Yes/no decisions go through VEER, 64-bit
sums, differences and products through a Triada guard (`rebuild/host/src/guard.rs`): its four channels
multiply to more than 2^64, so no wrong 64-bit result can pass; operands that were already wrong are
not covered.

Practice run on the Triada code (36 calculations, `out/run-app/`): the Rust version, written from the
approved spec alone, matched the Python original on 6,653 of 6,653 recorded cases and on 384,000 varied
inputs (two seeds); 8 of 8 planted bugs were caught. This shows equality on tested inputs, not a proof.

Demo (`examples/logic_demo`): VEER confirmed the shipping rule from 8 of 8 combinations,
96,000 varied inputs without a disagreement, 3 of 3 planted bugs caught. `logic decide` also shows the
confirmed rules in the `report.html` of that folder, if `analyze` wrote one there. Not covered: other source
languages, random numbers, shared state, files, screens and network.

A case over 5 seconds on the original is marked `"skipped"` and the run goes on; after 240 seconds the
cases still open are marked too. `prove` counts them apart and does not ask the rebuild about them, so a
skipped case is untested, not equal. A rebuild that hangs still ends the run, with a clear message.
Varied inputs include changed texts; `"limits": ["fixed"]` keeps an argument as recorded.
The rebuild refuses a call with half a character (`\ud83d`) or a whole number above 128 bits and goes on;
where the original gives a value for it, `prove` reports a difference. Programs built before 2026-12-28 stop there
until they are built again.

## Install as a Claude Code plugin
Inside Claude Code (done on this computer on 2026-12-23; it writes to the user profile):

    /plugin marketplace add <full path of this folder>
    /plugin install reforge@reforge-local

Claude Code reads the plugin from this folder: an edit here is live in the next session or after
`/reload-plugins`, without an update.

Then: `/reforge:reforge <what to take apart, and what must be better>`.

## Limits
- `distance` reads Python source only. For another language compare names and runs by hand.
- VEER learns only rules with up to five yes/no inputs and one yes/no output. Its guesses for
  unseen cases are hypotheses: test them on the target. In your own 1.2 study direct search
  (80.01 %) beat the swarm vote (78.78 %) and the leader (69.50 %), so `learn` shows all three.
- On Windows the Rust core runs in Docker (images `python:3.12-slim` and, to rebuild,
  `veer-trace-hybrid:dev`), without network. Without Docker `learn` uses Python and says so.
- The kit guards one operation: the score sum before selection. It is not a guard for all of VEER.
- Not connected: the 1.5 sensor pilot and the web stand, which stay in your VEER folder.
- The leak check finds distinctive names and code-looking text, and warns when the words of a name stand
  together ("Order of two"); ordinary prose can trigger that warning. It does not find reordered words,
  synonyms, copied ideas or structure. It cannot
  see names inside compiled files and lists those under `leak_check_blind_for`.
- REA here gives imports, exports, resources, certificates and entropy. It does not decompile. Its
  JavaScript analysis (a Windows component is missing) and firmware regions (Linux only) do not work on
  this computer.
- Two agents of one model are a discipline, not a legally independent clean room.
- The oracle runs both programs and proves equality only on the cases given.
- `distance` compares Python code shape, names and identical lines. Programs that do the same job share
  some shape by necessity, so it gives numbers for a reviewer, not a legal verdict.
- The system stops for you at rights, spec review and release. It does not deploy by itself.
