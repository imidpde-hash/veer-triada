"""Command line: python -m reforge <command>. Run from the engine folder or set PYTHONPATH to it."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from . import atoms, binary, check, ledger, oracle, report, server, spec

PLUGIN = Path(__file__).resolve().parents[2]


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _lines(path):
    return [json.loads(line) for line in Path(path).read_text("utf-8-sig").split("\n") if line.strip()]


def _program(path):
    path = str(Path(path).resolve())
    return [sys.executable, path] if path.endswith(".py") else [path]


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="reforge")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("analyze", help="decompose a folder, write atoms.json and report.html")
    p.add_argument("target"), p.add_argument("out")
    p.add_argument("--deep", action="store_true", help="also read compiled files with REA (automatic for a single file)")
    p = sub.add_parser("inspect", help="static facts about one exe, dll, ELF, zip, wasm or SQLite file, through REA")
    p.add_argument("file")
    p = sub.add_parser("barrier", help="check that a spec leaks nothing from the original")
    p.add_argument("spec"), p.add_argument("atoms")
    p = sub.add_parser("oracle", help="RUNS both programs on every case and compares")
    p.add_argument("original"), p.add_argument("rebuilt"), p.add_argument("cases")
    p.add_argument("--workers", type=int, default=8, help="use 1 if the programs share files or ports")
    p = sub.add_parser("fuzz", help="RUNS both programs on invented inputs until they disagree")
    p.add_argument("original"), p.add_argument("rebuilt"), p.add_argument("cases")
    p.add_argument("--seconds", type=int, default=30), p.add_argument("--seed", type=int, default=1)
    p.add_argument("--workers", type=int, default=8, help="use 1 if the programs share files or ports")
    p = sub.add_parser("lab", help="check the core itself: complete proof, fuzzing, speed, guessing accuracy")
    p.add_argument("action", choices=("prove", "fuzz", "cross", "speed", "accuracy"))
    p.add_argument("--seconds", type=int, default=20), p.add_argument("--seed", type=int, default=1)
    p = sub.add_parser("distance", help="how much of the original's code structure appears in the rebuild")
    p.add_argument("original"), p.add_argument("rebuilt"), p.add_argument("--spec", help="names in its interface are allowed")
    p = sub.add_parser("logic", help="large programs: take out only logic and calculations, rebuild in Rust, compare")
    p.add_argument("action", choices=("survey", "observe", "decide", "build", "prove"))
    p.add_argument("target", help="the program's folder; for build the folder with the Rust rebuild")
    p.add_argument("run", nargs="?", help="folder with units.json and cases.jsonl")
    p.add_argument("--program", help="prove: the rebuilt program")
    p.add_argument("--seconds", type=int, default=30), p.add_argument("--seed", type=int, default=1)
    p = sub.add_parser("diverge", help="first differing step of two JSONL traces")
    p.add_argument("left"), p.add_argument("right")
    sub.add_parser("selftest", help="exhaustive Triada single-fault check")
    p = sub.add_parser("learn", help="VEER 1.5 finds a rule from yes/no observations (JSONL)")
    p.add_argument("observations"), p.add_argument("--engine", choices=("both", "rust", "python"), default="both")
    p.add_argument("--grammar", choices=("counting", "extended"), default="counting")
    p.add_argument("--ticks", type=int, default=12), p.add_argument("--seed", type=int, default=42)
    p.add_argument("--save", help="write the full state trace here, for regress")
    p = sub.add_parser("regress", help="first tick and field where two saved runs differ")
    p.add_argument("before"), p.add_argument("after")
    p = sub.add_parser("hybrid", help="status, replay, verify or build the VEER x Triada x Rust kit")
    p.add_argument("action", choices=("status", "replay", "verify", "build"))
    p = sub.add_parser("ledger", help="verify the evidence ledger of an output folder")
    p.add_argument("out")
    p = sub.add_parser("serve", help="local page and API on 127.0.0.1")
    p.add_argument("out"), p.add_argument("--port", type=int, default=8790)
    args = parser.parse_args(argv)

    if args.command == "serve":
        try:
            httpd = server.make_server(args.out, args.port)
        except OSError as error:
            print(f"Port {args.port} is not available ({error}). Choose another with --port.", file=sys.stderr)
            return 1
        print(f"http://127.0.0.1:{args.port}/", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    ok = True
    if args.command == "analyze":
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        found = atoms.decompose(args.target)
        target = Path(args.target).resolve()
        base = target if target.is_dir() else target.parent
        if args.deep or target.is_file():
            for item in found["files"]:
                if item["language"] == "binary":
                    item["inspection"] = binary.inspect(base / item["path"], out / "rea")
        body = json.dumps(found, ensure_ascii=False, indent=1)
        (out / "atoms.json").write_text(body, "utf-8")
        (out / "report.html").write_text(report.render(found), "utf-8")
        ledger.append(out / "ledger.jsonl", "analyst", "analyze",
                      {"target": found["root"], "files": len(found["files"]),
                       "atoms_sha256": hashlib.sha256(body.encode()).hexdigest()})
        result = {"files": len(found["files"]), "skipped": len(found["skipped"]),
                  "functions": sum(len(f.get("functions", [])) for f in found["files"]),
                  "compiled_files": sum(f["language"] == "binary" for f in found["files"]),
                  "compiled_files_read": sum("inspection" in f for f in found["files"])}
    elif args.command == "inspect":
        result = binary.inspect(args.file)
    elif args.command == "barrier":
        found = _json(args.atoms)
        candidate = _json(args.spec)
        problems = spec.check(candidate, found)
        ok, result = not problems, {"passed": not problems, "problems": problems,
                                    "warnings": spec.warnings(candidate, found),
                                    "leak_check_blind_for": spec.names_unknown(found)}
    elif args.command == "oracle":
        result = oracle.compare(_program(args.original), _program(args.rebuilt), _lines(args.cases),
                                workers=args.workers)
        ok = result["equivalent_on_cases"]
    elif args.command == "fuzz":
        from . import fuzz
        result = fuzz.fuzz(_program(args.original), _program(args.rebuilt), _lines(args.cases),
                           args.seconds, args.seed, args.workers)
        ok = not result["disagreements"]
    elif args.command == "lab":
        from . import accuracy, lab
        timed = {"seconds": args.seconds, "seed": args.seed}
        result = {"prove": lab.prove, "fuzz": lambda: lab.fuzz(**timed), "cross": lambda: lab.cross(**timed),
                  "speed": lab.speed, "accuracy": lambda: accuracy.measure(args.seed)}[args.action]()
        ok = not result.get("failures") and not result.get("disagreements")
    elif args.command == "distance":
        from . import distance
        result = distance.measure(args.original, args.rebuilt, _json(args.spec) if args.spec else None)
        ok = not result["copied_run_found"] and not result["shared_distinctive_names"]
    elif args.command == "logic":
        from . import logic
        if args.action in ("survey", "build"):
            result = logic.survey(args.target) if args.action == "survey" else {"built": str(logic.build(args.target))}
        else:
            run = Path(args.run or "")
            units, cases = _json(run / "units.json"), _lines(run / "cases.jsonl")
            if args.action == "observe":
                result = [{**c, **a} for c, a in zip(cases, logic.observe(args.target, units, cases))]
            elif args.action == "decide":
                found = _json(run / "atoms.json") if (run / "atoms.json").is_file() else None
                result = logic.decisions(args.target, units, cases)
                if found:
                    (run / "report.html").write_text(report.render(found, result, units), "utf-8", "backslashreplace")
                else:
                    print("report.html not written: no atoms.json here, run analyze into this folder first", file=sys.stderr)
            else:
                recorded = logic.compare(args.target, units, cases, args.program)
                result = {"recorded": recorded, "fuzz": logic.fuzz(args.target, units, cases, args.program,
                                                                   args.seconds, args.seed)}
                ok = not (recorded["disagreements"] or recorded["units_never_giving_a_value"]
                          or result["fuzz"]["disagreements"] or not result["fuzz"]["inputs_tried"])
    elif args.command == "diverge":
        result = {"divergence": oracle.first_divergence(_lines(args.left), _lines(args.right))}
        ok = result["divergence"] is None
    elif args.command == "selftest":
        result = check.exhaustive_single_faults()
        ok = result["missed"] == 0 and result["false_alarms"] == 0
    elif args.command == "learn":
        from . import hybrid
        result, full = hybrid.learn(_lines(args.observations), args.ticks, args.seed, args.engine,
                                    args.grammar)
        if args.save:
            Path(args.save).write_text(json.dumps(full), "utf-8")
        ok = result["fits_observations"] and result["rust_and_python_identical"] is not False
    elif args.command == "regress":
        from . import hybrid
        result = hybrid.compare(_json(args.before), _json(args.after))
        ok = result["ok"]
    elif args.command == "hybrid":
        from . import hybrid
        result = {"status": hybrid.status, "replay": hybrid.replay, "verify": hybrid.verify,
                  "build": lambda: hybrid.build(PLUGIN / "out" / "rust")}[args.action]()
        ok = not result.get("changed_since_copy") and result.get("rust_python_and_stored_identical", True)
    else:
        result = ledger.verify(Path(args.out) / "ledger.jsonl")
        ok = result["ok"]
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text.encode("utf-8", "backslashreplace").decode("utf-8"))  # half a character is printed as \ud83d
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyError as error:
        sys.exit(f"Input problem: missing field {error}")
    except (ValueError, TypeError, OSError, AssertionError) as error:
        sys.exit(f"Input problem: {error}")
