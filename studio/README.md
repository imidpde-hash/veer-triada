# SemmiCore Reforge (desktop product)

A Windows program that brings the clean-room method to a table of measurements. It works offline. This page describes version 2.4 of 2026-12-24. **The source, prices and customer documents are not part of this repository.**

| Role | What it does |
|---|---|
| Analyst | loads yes/no measurements, sees VEER's rule and its open cases, writes the specification |
| Owner | reads the exact version and signs it (Ed25519) |
| Builder | receives only the signed specification, builds a Rust table and returns it |
| Study | freezes a prediction first and compares it with new data afterwards, repeats and conflicts are excluded |

Recorded checks of 2.4: 72 unit tests plus window, command line, signature and isolation tests, all passed on Windows ([log](proof/tests.txt)). On 2026-12-31, 69 of the 72 unit tests passed on Linux. The other three need Windows or the third-party REA modules.

Three teaching examples show that the program also reports when its guess is bad:

| Case | Vote | Most common answer |
|---|---|---|
| [control](proof/study/control.md) | 6 of 6 | 3 of 6 |
| [conflict in the data](proof/study/conflict.md) | no score, blocked | no score |
| [changed conditions](proof/study/shift.md) | 0 of 3 | 3 of 3 |

The data in these examples is invented for the test.
