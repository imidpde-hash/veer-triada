# VEER reads a finished circuit

New experiment of 2026-12-31, made while this repository was put together. It joins all three ideas on one question: can VEER recover readable logic from a finished FPGA netlist, if every cell is a black box?

1. Yosys turns a Triada block into iCE40 cells. A cell with four inputs is a table of 16 bits.
2. `netlogic` asks a cell one question at a time and gives the answers to VEER. Triada guards the score.
3. VEER returns a formula. The whole block is written again as Verilog from the formulas.
4. A SAT solver compares the new block with the original. A deliberately damaged copy must fail.

| Result | Number |
|---|---|
| Blocks | 7, with 703 cells and 40 different cell tables |
| Exact formulas | 40 of 40, 29 of them from the catalogue, the others with up to 6 swarms |
| Proven equal to the original | 7 of 7 |
| Damaged copies refuted | 7 of 7 |
| Single faults caught inside the learner | 160 of 160, run unchanged |
| Questions per 16-row cell | 12.4 when VEER chooses them, 14.3 in random order |

Limits: only combinational cells of blocks whose source is known, so the answer could be checked. Reading a table directly takes 16 questions and is simpler. The point is the readable formula and the proof, not speed. Results: `results.json`, recovered Verilog: `recovered/`.

```bash
python -m unittest discover -s tests          # 13 tests, no circuit tools
python -m netlogic.experiment                 # needs the environment of triada/app
```
