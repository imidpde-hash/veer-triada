# Reproduce

Tested on 2026-12-31 on Linux x86-64 with Python 3.13 (Reforge containers: 3.12), Rust 1.100, Verilator 5.54, Yosys 0.70 and nextpnr 0.11.

## Fast, only Python 3.11+

```bash
bash tools/verify.sh          # about half a minute
FULL=1 bash tools/verify.sh   # also the byte-for-byte replays, about two minutes
```

## One by one

| What | Commands | Time here |
|---|---|---|
| VEER 1.1, complete | `cd veer && python -B test_task.py --full` | 13 s |
| VEER × Triada 1.5, complete | `cd stand && python -B verify.py --full` | 80 s |
| Hybrid, 384 states and all campaigns | `cd hybrid && python -B verify.py && python -B test_languages.py` (Linux x86-64) | 5 s |
| Triada model | `cd triada/app && python -m unittest discover -s tests && python -m triada.verify` | 40 s |
| Mathematics of the lanes | `python triada/lanes/proofs/verify_claims.py` | 3 s |
| JavaScript port | `cd triada/js && node test.mjs` | 1 s |
| Reforge tests | see below | 35 s |
| New netlist experiment, fast tests | `cd labs/netlist && python -m unittest discover -s tests` | 6 s |

## Circuits

```bash
cd triada && python -m venv .venv && . .venv/bin/activate
pip install -r app/requirements.txt          # Windows: --require-hashes -r app/requirements.lock.txt
cd app
python -m unittest discover -s tests_rtl     # 79 tests, 2 minutes
python -m triada_rtl.verify                  # comparisons, netlists, 21 SAT proofs, about 10 minutes
python -m triada_rtl.core_verify             # sequential core, about 6 minutes
python -m triada_rtl.pnr                     # place and route for iCE40-HX8K
```

The Verilog in `triada/artifacts/rtl` is generated again and must match `SHA256SUMS`.

Parallel sum: `triada/lanes/fpga/run_pnr.sh` for routing, `tb/tb_main.cpp` with Verilator parameters `-GK -GAW -GLAZY -GCHECK -GPIPE` for the 1,000 tests.

Virtual board (Verilator 5.5 or newer, zlib, lz4):

```bash
cd board && bash scripts/build_sim.sh && python3 scripts/regress.py --jobs 2
```

## Reforge and the Rust core

Reforge runs foreign programs only in containers without a network. It expects two local images:

```bash
docker pull python:3.12-slim
printf 'FROM rust:1.90-slim\nRUN rustup component add clippy\n' | docker build -t veer-trace-hybrid:dev -
cd reforge && export PYTHONPATH=$PWD/engine PYTHONDONTWRITEBYTECODE=1
python -m unittest discover -s tests
python -m reforge hybrid build     # rebuild the core and compare its output with the stored one
python -m reforge lab prove        # every sum and every fault, needs a fast processor or a longer limit
python -m reforge logic prove examples/triada_app out/run-app/analysis --program <built program> --seconds 60
```

No Docker service on a Linux machine? `tools/docker` is a small stand-in that gives each command its own namespaces: no network, a read-only system, a private `/tmp`. It needs root, `/usr/bin/python3.12` and a Rust toolchain in `/root`, and is a test helper, not a security boundary equal to Docker. The run of 2026-12-31 used it:

```bash
STANDIN=1 bash tools/verify.sh
```

One test needs the third-party program REA and is skipped without it.

## Real computers

`triada/lanes/bench/TriadaBench.cs` runs in Windows PowerShell 5.1 without installation:

```powershell
$src = [IO.File]::ReadAllText("$PWD\triada\lanes\bench\TriadaBench.cs")
$cp = New-Object System.CodeDom.Compiler.CompilerParameters
$cp.CompilerOptions = '/optimize+'; $cp.GenerateInMemory = $true
[void]$cp.ReferencedAssemblies.Add('System.dll'); [void]$cp.ReferencedAssemblies.Add('System.Core.dll')
Add-Type -TypeDefinition $src -Language CSharp -CompilerParameters $cp
[TriadaBench]::Run(1000, 512, 7, 20261127, 'my-pc') | Set-Content results_my-pc.csv
```

To compare VEER on another PC, use `stand/portable.py`: `pack` makes a kit without answers, `run` computes, `compare` checks the files byte for byte.
