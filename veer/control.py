"""Operate only the local veer-standalone project. Does not change Docker Desktop settings."""

import argparse
import json
import subprocess
import sys
import urllib.request
import webbrowser

from test_task import ROOT, verify_files
from veer import VERSION
from veer.engine import canonical

URL = "http://127.0.0.1:8765"


def compose(*args):
    cmd = ["docker", "compose", "-p", "veer-standalone", "-f", str(ROOT / "compose.yaml"), *args]
    subprocess.run(cmd, check=True, cwd=ROOT)


def smoke():
    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with local.open(URL + "/api/health", timeout=5) as response:
        if json.load(response) != {"status": "ok", "version": VERSION}:
            raise RuntimeError("Unexpected service")
    for config, expected in [
        ({}, "f84d65e6003bcd4dacbbe8b9811cf6f764f5157728eceb1dc354af0a3ebe8b9b"),
        ({"world": 3}, "131b90ac4029c6cb4e4f40fedfc37dff986489e1b6b3dbef94bd6a5097d7113b"),
        (
            {"mode": "extended", "source": "parity", "world": 42, "tacts": 1},
            "365895821cbd202688da00051b1e55f42afe59841528cb8bbb788bd99be95391",
        ),
        (
            {"mode": "formula", "source": "logic"},
            "f844f9c0372e19be604abc0d8aac50db63aaed8236bda678007b541f29dec900",
        ),
    ]:
        req = urllib.request.Request(
            URL + "/api/run", canonical(config), {"Content-Type": "application/json"}
        )
        with local.open(req, timeout=10) as response:
            result = json.load(response)
        if result["digest"] != expected:
            raise RuntimeError("Unexpected report digest")
    print(f"VEER {VERSION} PASSED | {URL}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["start", "stop", "rebuild", "check", "remove"])
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    if args.action == "stop":
        compose("stop")
        return
    if args.action == "remove":
        compose("down")
        return
    verify_files(ROOT)
    if args.action in ("start", "rebuild"):
        flags = ["--build"] if args.action == "rebuild" else []
        compose("up", "-d", "--wait", "--wait-timeout", "65", *flags)
    smoke()
    if args.open:
        webbrowser.open(URL)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"VEER failed: {error}", file=sys.stderr)
        sys.exit(1)
