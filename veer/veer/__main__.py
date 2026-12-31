"""Command line interface to the same engine used by the local web app."""

import argparse
import json
import sys
from pathlib import Path

from .bench import run as benchmark
from .lab import experiment, verify
from .web import create_server


def main():
    parser = argparse.ArgumentParser(prog="python -m veer")
    commands = parser.add_subparsers(dest="action", required=True)
    p = commands.add_parser("run", help="Run a blind experiment")
    p.add_argument("--config", type=Path, help="Read a complete JSON config")
    p.add_argument("--output", type=Path)
    p.add_argument("--source", choices=["demo", "switch", "logic", "custom", "rows", "parity"])
    p.add_argument("--mode", choices=["table", "formula", "extended"])
    p.add_argument("--rule")
    p.add_argument("--rows", type=Path)
    p.add_argument("--fixed", action="store_true")
    for option in ("world", "seed", "tacts", "horizon", "change", "holdout"):
        p.add_argument("--" + option, type=int)
    p = commands.add_parser("verify", help="Recompute all fields in a saved run")
    p.add_argument("report", type=Path)
    p = commands.add_parser("bench", help="Recompute all comparison CSVs")
    p.add_argument("--output", type=Path, default=Path("results"))
    p = commands.add_parser("serve")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--container", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.action == "serve":
        with create_server("0.0.0.0" if args.container else "127.0.0.1", args.port) as http:
            print(f"VEER on port {http.server_port}", flush=True)
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass
        return 0
    if args.action == "bench":
        print(json.dumps(benchmark(args.output), indent=2))
        return 0
    if args.action == "verify":
        match = verify(json.loads(args.report.read_text(encoding="utf-8-sig")))
        print("MATCH" if match else "MISMATCH")
        return 0 if match else 1
    data = json.loads(args.config.read_text(encoding="utf-8-sig")) if args.config else {}
    if not isinstance(data, dict):
        parser.error("Expected an object in --config")
    data.update(
        {
            k: v
            for k, v in vars(args).items()
            if k not in ("action", "config", "fixed", "rows", "output") and v is not None
        }
    )
    if args.fixed:
        data["early"] = False
    if args.rows:
        data["source"] = "rows"
        data["rows"] = args.rows.read_text(encoding="utf-8-sig").strip().splitlines()
    result = experiment(data)
    if args.output:
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    print(
        json.dumps(
            {k: v for k, v in result.items() if k not in ("frames", "future", "config")}, indent=2
        )
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, RecursionError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)
