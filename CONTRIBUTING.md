# Contributing

Questions, doubts and corrections are welcome in the issues, in English, German or Russian.

**To report a wrong claim**, name the line in [docs/EVIDENCE.md](docs/EVIDENCE.md), the command you ran, what you expected and what you saw. A result that contradicts this repository is worth more than praise.

**To change code:**

1. Run `bash tools/verify.sh` before and after.
2. The learner has two versions, Rust and Python. Change both, then run the checks in `reforge/README.md` under "lab".
3. Code, names and comments are in English. Older reports are in Russian and stay as they are.
4. Files under `veer/`, `stand/`, `hybrid/`, `reforge/` and `triada/` are recorded in `docs/provenance.csv`. If you change one on purpose, say so in the pull request, the maintainer renews the list.
5. A new number needs its command, its seed and its limit.

By contributing you agree that your contribution is under the [Apache License 2.0](LICENSE).

The project is led by one person, Imre Mindak. Answers may take a while.
