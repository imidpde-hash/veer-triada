"""Local worker plus optional read-only reference replay on two existing PCs."""

import concurrent.futures
import json
import os
import subprocess
from pathlib import Path

from run import SAMPLE, fixture, future

IMAGE = "veer-hybrid:1.0"
WORKER = [
    "docker",
    "run",
    "--rm",
    "--network",
    "none",
    "--read-only",
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
    "--pids-limit",
    "32",
    "--memory",
    "512m",
    "--pull=never",
    "-i",
    IMAGE,
]
# Your own peers, for example VEER_PEERS='{"second PC": "user@host"}'. Without them only the local check runs.
HOSTS = json.loads(os.environ.get("VEER_PEERS", "{}"))
# Only a fixed synthetic test travels over the pre-existing SSH links. No command
# or file path is accepted from a model, input trace or remote response.
PROBE = """from pathlib import Path
import sys,hashlib,json
z=Path.home()/"VEER-stand-replay-150-795932ff"/"kit.zip"
if hashlib.sha256(z.read_bytes()).hexdigest()!="795932ffbeb496d5aad03824d4245563ebf3b2d519ec33b161ad35724e244483":raise RuntimeError("kit mismatch")
sys.path.insert(0,str(z))
from wide import demo
trial=demo("triada")["trial"]
print(json.dumps({"states":trial["trace"],"law":int(trial["effective"],2),"used":trial["event"]["used"],"future":trial["future"]}))
"""


def peer(name):
    key = Path(os.environ.get("VEER_SSH_KEY", Path.home() / ".ssh" / "id_ed25519"))
    cmd = [
        "ssh",
        "-T",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "ConnectTimeout=6",
        "-i",
        str(key),
        HOSTS[name],
        "python -I -B -",
    ]
    try:
        p = subprocess.run(
            cmd,
            input=PROBE.encode("ascii"),
            capture_output=True,
            timeout=22,
            check=True,
        )
        return json.loads(p.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise RuntimeError(
            f"{name} reference unavailable, no cluster certification"
        ) from exc


def worker(job=None):
    data = b"" if job is None else json.dumps(job).encode()
    args = WORKER if job is None else [*WORKER, "--stdin"]
    p = subprocess.run(args, input=data, capture_output=True, timeout=70, check=False)
    if p.returncode:
        raise RuntimeError("Hybrid worker failed. Check Docker and the local build.")
    result = json.loads(p.stdout)
    if not result.get("verified"):
        raise ArithmeticError("Unverified result")
    return result


def control(cluster=False):
    if cluster and not HOSTS:
        raise RuntimeError("Set VEER_PEERS first: one machine is not counted as several")
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        pending = {name: pool.submit(peer, name) for name in HOSTS} if cluster else {}
        result = worker()
        rule, _, _, last = fixture(22)
        selected = result["model"]["effective"]
        trial = {
            "states": result["state_hashes"],
            "law": selected,
            "used": result["event"]["used"],
            "future": future(last, rule, selected),
        }
        ref = json.loads((SAMPLE / "triada.json").read_text())["trial"]
        if trial != {
            "states": ref["trace"],
            "law": int(ref["effective"], 2),
            "used": ref["event"]["used"],
            "future": ref["future"],
        }:
            raise ArithmeticError("Gaming PC reference mismatch")
        nodes = ["Gaming PC"]
        for name, f in pending.items():
            if f.result() != trial:
                raise ArithmeticError(f"{name} differs from local result")
            nodes.append(name)
    event = result["event"]
    return {
        "scenario": "VEER wide case 22, one simulated corrupted residue",
        "matched_nodes": len(nodes),
        "nodes": nodes,
        "states_per_node": len(trial["states"]),
        "worlds": 64,
        "sum_expected": event["audit"]["expected"],
        "decoded_first": event["audit"]["decoded"],
        "used": event["used"],
        "affected_channel_modulus": event["audit"]["mismatched_moduli"][0],
        "correct_residue": event["audit"]["expected"] % 16,
        "recorded_residue": event["after"][1],
        "checked_scores": result["checks"],
        "recorded_words": result["recorded_words"],
        "reconstructed_scores": result["reconstructed_scores"],
        "future_matches": trial["future"],
        "future_total": 4096,
        "known_inputs": result["model"]["known_mask"].bit_count(),
        "crystallized": result["model"]["locked"].bit_count(),
        "unobserved": len(result["model"]["forks"]),
        "rule": trial["law"],
        "formula": result["model"]["formula"],
        "learner": result["route"]["veer"],
        "checker": result["route"]["triada"],
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cluster", action="store_true")
    print(json.dumps(control(parser.parse_args().cluster), indent=2))
