#!/bin/bash
# Build the virtual board: Verilator -> C++ -> triada_board_sim
# Linux: bash scripts/build_sim.sh. Windows: run inside an MSYS2 UCRT64 shell.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
FILES=$(grep -v '^#' scripts/rtl_files.txt | tr '\r\n' '  ')
rm -rf build/obj_dir
mkdir -p build
verilator --cc --exe --build -j "${JOBS:-4}" \
  --top-module triada_board_top --timescale 1ps/1ps \
  --trace-fst --x-assign unique --x-initial unique \
  -Wall -Wno-fatal -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM \
  -CFLAGS "-std=c++17 -O2" \
  -LDFLAGS "-lz -llz4" \
  -MAKEFLAGS "OPT_GLOBAL=-O2 OPT_FAST=-O2" \
  --Mdir build/obj_dir -o triada_board_sim \
  $FILES "$ROOT/sim/sim_main.cpp" > build/build.log 2>&1
rc=$?
echo "verilator/build exit=$rc"
grep -E "%Error|error:" build/build.log | head -40
ls -la build/obj_dir/triada_board_sim* 2>/dev/null
exit $rc
