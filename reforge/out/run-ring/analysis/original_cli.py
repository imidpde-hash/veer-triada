"""Oracle harness: runs the ORIGINAL ring.py on one JSON request.

Reads ONE JSON value from stdin and prints ONE JSON object to stdout.

  request  {"op": str, "n": int, "canonical_zero": bool, "args": [int, ...]}
  reply    {"ok": true, "result": int | bool}   or   {"ok": false}

The exit code is always 0. ring.py is loaded read-only by file path; no
bytecode cache is written next to it.

Harness limits (stricter than the original, stated in the spec):
  * n must be an int in 2..64 for every op (fold/nfold ignore its value);
  * canonical_zero must be a JSON boolean for every op;
  * every argument must be an int (not bool) with |value| < 2^1024;
  * fold/nfold: k must be in 1..1024.
"""
import importlib.util
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True

RING_PATH = Path(__file__).resolve().parents[3] / "examples" / "triada_app" / "triada" / "ring.py"

N_MIN, N_MAX = 2, 64
ARG_LIMIT = 1 << 1024
FOLD_K_MAX = 1024

# op name -> (where it lives, number of args)
OPS = {
    "norm": ("ring", 1),
    "add": ("ring", 2),
    "sub": ("ring", 2),
    "neg": ("ring", 1),
    "rot": ("ring", 2),
    "ctz": ("ring", 1),
    "is_negative": ("ring", 1),
    "encode": ("ring", 1),
    "decode": ("ring", 1),
    "residue": ("ring", 1),
    "mask": ("attr", 0),
    "sign_bit": ("attr", 0),
    "fold": ("module", 2),
    "nfold": ("module", 2),
}


def _load():
    spec = importlib.util.spec_from_file_location("ring_original_readonly", RING_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _handle(request):
    if not isinstance(request, dict):
        return None
    for key in ("op", "n", "canonical_zero", "args"):
        if key not in request:
            return None
    op, n, cz, args = request["op"], request["n"], request["canonical_zero"], request["args"]
    if not isinstance(op, str) or op not in OPS:
        return None
    if not _is_int(n) or not N_MIN <= n <= N_MAX:
        return None
    if not isinstance(cz, bool):
        return None
    if not isinstance(args, list):
        return None
    where, arity = OPS[op]
    if len(args) != arity:
        return None
    for value in args:
        if not _is_int(value) or not -ARG_LIMIT < value < ARG_LIMIT:
            return None

    ring_module = _load()
    if where == "module":
        x, k = args
        if k > FOLD_K_MAX:
            return None
        result = getattr(ring_module, op)(x, k)
    else:
        ring = ring_module.Ring(n, canonical_zero=cz)
        if where == "attr":
            result = getattr(ring, op)
        else:
            result = getattr(ring, op)(*args)
    if not (_is_int(result) or isinstance(result, bool)):
        return None
    return result


def main():
    reply = {"ok": False}
    try:
        raw = sys.stdin.buffer.read().decode("utf-8-sig")
        result = _handle(json.loads(raw))
        if result is not None:
            reply = {"ok": True, "result": result}
    except Exception:
        reply = {"ok": False}
    sys.stdout.write(json.dumps(reply) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
