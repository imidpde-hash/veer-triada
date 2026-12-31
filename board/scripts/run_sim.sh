#!/bin/bash
# Run the virtual board. Arguments are passed to triada_board_sim unchanged.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -d /ucrt64/bin ] && export PATH=/ucrt64/bin:$PATH
cd "$ROOT" || exit 1
exec "$ROOT/build/obj_dir/triada_board_sim" "$@"
