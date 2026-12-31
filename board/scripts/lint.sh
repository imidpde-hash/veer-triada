#!/bin/bash
# RTL lint: verilator --lint-only. Usage: lint.sh <top> <files...>
set -u
TOP="$1"; shift
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
verilator --lint-only -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM \
  --timescale 1ps/1ps --top-module "$TOP" "$@" 2>&1
echo "lint exit=$?"
