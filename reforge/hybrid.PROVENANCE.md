# hybrid/

Copied on 2026-12-23 from the author's `trace-kit` (here: `../hybrid/`), unchanged.
`hybrid.origin.sha256` and `hybrid.origin.bin` keep the original copy; `python -m reforge hybrid status`
lists the files Reforge has changed since (Phase A, 2026-12-23: the Rust core, `veer/engine.py`,
`veer/formula.py`, `run.py` and the built binary).

- `veer/`, `veer_mini.py`: VEER engine as used by the 1.5 stand (package version string 1.1.0).
- `triada/rns.py`: Triada residue module, identical to commit c69f3d5 of the Triada history.
- `src/`: the Rust core, no external crates, no unsafe code.

Author of Triada and VEER: Imre Mindak. Licence since 2027-01-01: Apache 2.0, see `../LICENSE`.
