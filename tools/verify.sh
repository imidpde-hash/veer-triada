#!/usr/bin/env bash
# Runs every check that needs only Python 3.11+ (Node.js and Linux x86-64 parts are used if present).
# FULL=1 adds the byte-for-byte replays.
set -u
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
PY=${PYTHON:-python3}
failed=0
check() { # name, folder, command...
  local name=$1 folder=$2 log start; shift 2
  log=$(mktemp); start=$SECONDS
  if (cd "$folder" && "$@") >"$log" 2>&1; then echo "ok    $name ($((SECONDS - start)) s)"
  else echo "FAIL  $name"; tail -n 15 "$log" | sed 's/^/      /'; failed=1; fi
  rm -f "$log"
}
check "repository: checksums, links, private data" . "$PY" tools/check_repo.py
if [ -n "${FULL:-}" ]; then
  check "VEER 1.1, complete" veer "$PY" -B test_task.py --full
  check "VEER x Triada 1.5, ten files byte for byte" stand "$PY" -B verify.py --full
else
  check "VEER 1.1" veer "$PY" -B test_task.py
  check "VEER x Triada 1.5" stand "$PY" -B verify.py
fi
# triada.verify writes a dated report, so it runs in a copy and leaves the stored one alone.
copy=$(mktemp -d); mkdir "$copy/artifacts"; cp -r triada/app "$copy/app"
check "Triada model, tests" "$copy/app" "$PY" -m unittest discover -s tests
check "Triada model, 12,753,484 cases" "$copy/app" "$PY" -m triada.verify
rm -rf "$copy"
check "Lanes, mathematics" . "$PY" triada/lanes/proofs/verify_claims.py
check "Netlist experiment" labs/netlist "$PY" -m unittest discover -s tests
check "Example: guarded sum" . "$PY" -B examples/guarded_sum.py
check "Example: learn the door rule" . env PYTHONPATH=reforge/engine "$PY" -B -m reforge learn examples/door.jsonl
command -v node >/dev/null && check "Triada in JavaScript" triada/js node test.mjs
if [ "$(uname -sm)" = "Linux x86_64" ]; then
  check "Hybrid: Rust equals Python, all campaigns" hybrid "$PY" -B verify.py
  check "Hybrid: Rust, Python and C++ agree" hybrid "$PY" -B test_languages.py
  path=$PATH
  [ -n "${STANDIN:-}" ] && path=$PWD/tools:$PATH   # STANDIN=1: tools/docker instead of Docker, needs root
  if [ -n "${STANDIN:-}" ] || docker image inspect python:3.12-slim veer-trace-hybrid:dev >/dev/null 2>&1; then
    check "Reforge, tests" reforge env PATH="$path" PYTHONPATH="$PWD/reforge/engine" "$PY" -m unittest discover -s tests
  else echo "skip  Reforge tests: the two container images are missing (see docs/REPRODUCE.md)"; fi
fi
[ $failed = 0 ] && echo "All checks passed." || echo "Some checks failed."
exit $failed
