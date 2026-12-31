#!/bin/sh
# Break copies of the core on purpose; the proof or the fuzzer must notice each one.
# Usage: mutants.sh [number]   (no number = all, one after another)
WANT=$1
try() { # number, name, file, sed expression
  [ -n "$WANT" ] && [ "$WANT" != "$1" ] && return
  rm -rf /tmp/m && mkdir /tmp/m && cp -r /src/lab /src/hybrid /tmp/m/ && cd /tmp/m/lab || exit 1
  sed -i "$4" "../hybrid/src/$3"
  cmp -s "../hybrid/src/$3" "/src/hybrid/src/$3" && { echo "$2: NOT APPLIED"; return; }
  CARGO_TARGET_DIR=/tmp/t cargo build --release --offline --locked >/tmp/log 2>&1 || { echo "$2: does not build"; tail -5 /tmp/log; return; }
  timeout 300 /tmp/t/release/reforge-lab prove >/dev/null 2>&1; code=$?
  case $code in 0) p="not seen";; 124) p="TIMED OUT, unknown";; *) p="CAUGHT";; esac
  /tmp/t/release/reforge-lab fuzz 3 1 >/tmp/f 2>&1 && f="not seen" || f="CAUGHT"
  echo "$2: proof $p, fuzzer $f"
}
try 1 "Triada channel ignored" triada.rs 's/&& audit.consistent != Some(false)//'
try 2 "independent recount ignored" triada.rs 's/shadow == Some(result) \&\& //'
try 3 "state saved before the check" veer.rs 's/^        let mut event = None;/        let mut event = None; self.mask = mask;/'
try 4 "strength redundant channel ignored" triada.rs 's/ \&\& (width == 3 || decoded % 511 == word\[3\])//'
try 5 "recount built from the scored values" veer.rs 's/                current + remembered$/                now + memory/'
