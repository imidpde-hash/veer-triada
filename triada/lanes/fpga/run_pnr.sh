#!/bin/bash
# Synthesis (Yosys) + place and route (nextpnr) on real Lattice device databases.
# Usage: ./run_pnr.sh  -> writes pnr/<name>/{synth.log,pnr.log,report.json} and pnr/summary.csv
set -u
cd "$(dirname "$0")"
mkdir -p pnr
echo "name,family,device,K,LAZY,CHECK,PIPE,status,fmax_mhz,lut4,ff,bram_used,bram_total,io_used,seconds" > pnr/summary.csv
run() {
  local fam=$1 K=$2 LAZY=$3 CHECK=$4 PIPE=$5
  local name="${fam}_K${K}_L${LAZY}_C${CHECK}_P${PIPE}"
  local d="pnr/$name"; mkdir -p "$d"
  local t0=$(date +%s)
  if [ "$fam" = ecp5 ]; then
    yosys -q -l "$d/synth.log" -p "read_verilog rtl/triada_bank_reduce.v; chparam -set K $K -set LAZY $LAZY -set CHECK $CHECK -set PIPE $PIPE fpga_top; synth_ecp5 -top fpga_top -json $d/out.json; stat" >/dev/null 2>&1
    timeout 900 nextpnr-ecp5 --85k --package CABGA381 --json "$d/out.json" --freq 200 --timing-allow-fail --seed 1 --report "$d/report.json" -l "$d/pnr.log" >/dev/null 2>&1
    dev="LFE5U-85F"
  else
    yosys -q -l "$d/synth.log" -p "read_verilog rtl/triada_bank_reduce.v; chparam -set K $K -set LAZY $LAZY -set CHECK $CHECK -set PIPE $PIPE fpga_top; synth_ice40 -top fpga_top -json $d/out.json; stat" >/dev/null 2>&1
    timeout 900 nextpnr-ice40 --hx8k --package ct256 --json "$d/out.json" --freq 100 --timing-allow-fail --seed 1 --report "$d/report.json" -l "$d/pnr.log" >/dev/null 2>&1
    dev="iCE40-HX8K"
  fi
  local rc=$?
  local t1=$(date +%s)
  python3 - "$d/report.json" "$name" "$fam" "$dev" "$K" "$LAZY" "$CHECK" "$PIPE" "$rc" "$((t1-t0))" >> pnr/summary.csv <<'PY'
import json, sys
path, name, fam, dev, K, LAZY, CHECK, PIPE, rc, secs = sys.argv[1:]
try:
    r = json.load(open(path))
    fmax = min(v["achieved"] for v in r["fmax"].values())
    u = r["utilization"]
    def g(*keys):
        for k in keys:
            if k in u: return u[k]["used"], u[k]["available"]
        return "", ""
    lut = g("TRELLIS_COMB", "ICESTORM_LC")[0]
    ff = g("TRELLIS_FF")[0]
    b_used, b_tot = g("DP16KD", "ICESTORM_RAM")
    io = g("TRELLIS_IO", "SB_IO")[0]
    status = "ok" if rc == "0" else f"rc{rc}"
    print(f"{name},{fam},{dev},{K},{LAZY},{CHECK},{PIPE},{status},{fmax:.1f},{lut},{ff},{b_used},{b_tot},{io},{secs}")
except Exception as e:
    print(f"{name},{fam},{dev},{K},{LAZY},{CHECK},{PIPE},error:{type(e).__name__},,,,,,,{secs}")
PY
  tail -1 pnr/summary.csv
}
run ice40 8 1 1 1
run ice40 8 1 1 0
run ice40 8 1 0 1
run ecp5 16 1 0 1
run ecp5 16 1 0 0
run ecp5 16 1 1 1
run ecp5 16 1 1 0
run ecp5 16 0 1 0
run ecp5 16 0 1 1
run ecp5 64 1 0 1
run ecp5 64 1 1 1
run ecp5 128 1 1 1
