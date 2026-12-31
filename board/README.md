# Virtual board

A digital twin of a small Triada board in SystemVerilog, simulated cycle by cycle with Verilator: core, memory with error correction, bus, screen output, lights and switches. A C++ bench adds clock jitter and a simple model of heat, supply and dust.

![Virtual board after a run](artifacts/frames/board-rev5.png)

- 71 of 71 regression tests compare it with the Triada model, on Windows and again on Linux on 2026-12-31.
- Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), tests: [docs/TEST.md](docs/TEST.md) (Russian).
- `triad_x2_unit` is a separate experiment with balanced ternary numbers and error correction.

No printed board exists. The physics is a teaching model, its numbers are not measurements.
