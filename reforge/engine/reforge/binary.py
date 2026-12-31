"""Static facts about compiled files and containers, read by REA (../rea, MIT, not bundled).

Only the fixed list of read-only operations below can run; the target is never executed.
An operation REA cannot do on this computer is listed with its reason, never hidden.
"""
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2]
REA = Path(os.environ.get("REFORGE_REA", PLUGIN.parent / "rea")) / "scripts" / "rea.mjs"
MAGIC = {b"MZ": "pe", b"\x7fELF": "elf", b"PK\x03\x04": "zip", b"\x00asm": "wasm",
         b"SQLite format 3\x00": "sqlite", b"\xcf\xfa\xed\xfe": "macho", b"\xce\xfa\xed\xfe": "macho"}
OPERATIONS = {
    "pe": ["inspect-pe-imports", "inspect-native-exports", "inspect-pe-load-config", "inspect-pe-certificates",
           "inspect-pe-resources", "inspect-byte-entropy", "inspect-rust-binary", "inspect-go-binary"],
    "elf": ["inspect-binary-layout", "inspect-native-exports", "inspect-elf-notes", "inspect-byte-entropy",
            "inspect-rust-binary", "inspect-go-binary"],
    "macho": ["inspect-macho", "inspect-byte-entropy"],
    "zip": ["inspect-artifact"],
    "wasm": ["inspect-wasm-artifact"],
    "sqlite": ["inspect-sqlite-database"],
}


def detect(head):
    return next((name for magic, name in MAGIC.items() if head.startswith(magic)), None)


def _rea(operation, path):
    home = PLUGIN / "out" / ".rea-home"  # keeps anything REA might save inside this folder
    home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, **{k: str(home) for k in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA")})
    done = subprocess.run(["node", str(REA), operation, str(path), "--json"], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, timeout=120)
    # Progress lines come first; the answer is the last JSON object of either stream.
    for line in reversed((done.stdout + "\n" + done.stderr).split("\n")):
        try:
            answer = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(answer, dict) and "rea_progress" not in answer:
            return answer
    return {"error": f"no answer (exit {done.returncode})"}


def _facts(operation, n):
    if operation == "inspect-pe-imports":
        return {"imports": {d["name"]: [f["name"] or f"#{f['ordinal']}" for f in d["functions"]]
                            for d in (n.get("imports") or []) + (n.get("delay_imports") or [])},
                "imphash": (n.get("imphash") or {}).get("md5")}
    if operation == "inspect-native-exports":
        return {"architecture": n.get("architecture"), "bits": n.get("bits"),
                "exports": [e.get("name") for e in n.get("exports") or []]}
    if operation == "inspect-byte-entropy":
        return {"entropy": n.get("file_entropy"),
                "high_entropy_ranges": sum(r.get("classification") == "high" for r in n.get("runs") or [])}
    if operation == "inspect-rust-binary":
        commits = [h["hash"] for h in (n.get("rustc_commit") or {}).get("hashes") or []]
        return {"built_with_rust": commits} if commits else {}
    if operation == "inspect-go-binary":
        return {"built_with_go": n["build_info"]} if n.get("build_info") else {}
    if operation == "inspect-artifact":
        for step in n.get("substeps") or []:
            graph = (step.get("evidence") or {}).get("normalized_result") or {}
            if step.get("operation") == "inventory_artifact" and "nodes" in graph:
                root = graph["manifest"]["root_artifact_id"]
                return {"contains": [{"format": x["format"], "bytes": x["size"], "sha256": x["sha256"]}
                                     for x in graph["nodes"] if x["artifact_id"] != root]}
    return {}


def inspect(path, save_to=None):
    path = Path(path).resolve()
    with open(path, "rb") as handle:
        kind = detect(handle.read(16))
    if kind is None:
        raise ValueError(f"{path.name}: not a compiled file or container this tool knows")
    result = {"file": path.name, "format": kind, "facts": {}, "evidence": {}, "unavailable": {}}
    if not REA.is_file() or not shutil.which("node"):
        result["unavailable"]["all"] = f"REA or Node.js not found ({REA})"
        return result

    def ask(operation):
        try:
            return _rea(operation, path)
        except (OSError, subprocess.TimeoutExpired) as error:
            return {"error": type(error).__name__}
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(ask, OPERATIONS[kind]))
    for operation, answer in zip(OPERATIONS[kind], answers):
        found = answer.get("normalized_result")
        if not isinstance(found, dict):
            result["unavailable"][operation] = str(answer.get("message") or answer.get("error") or "no result")[:200]
            continue
        result["evidence"][operation] = answer.get("evidence_id")
        result["facts"].update(_facts(operation, found))
        if save_to:
            folder = Path(save_to)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{path.name}.{operation}.json").write_text(json.dumps(answer, indent=1), "utf-8")
    return result
