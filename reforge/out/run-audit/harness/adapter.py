"""Neutral test adapter for the audit run. Written by the orchestrator, not by team A or B.

Usage: python adapter.py <command...>
Reads one case from stdin: {"stdin": "<text sent to the program>"}.
Runs the command once with that text and prints one JSON value:
{"exit": <code>, "stdout": [<each output line, parsed as JSON when it is JSON>],
 "stdout_text": "<exact bytes as text>", "stderr_text": "<exact text>"}
"""
import json
import subprocess
import sys


def main():
    case = json.loads(sys.stdin.read())
    text = case.get("stdin", "") if isinstance(case, dict) else ""
    if not isinstance(text, str):
        text = json.dumps(text)
    try:
        done = subprocess.run(sys.argv[1:], input=text.encode("utf-8", "surrogatepass"),
                              capture_output=True, timeout=10)
    except subprocess.TimeoutExpired:
        print(json.dumps({"exit": "timeout"}))
        return
    lines = []
    text_out = done.stdout.decode("utf-8", "replace")
    for raw in text_out.splitlines():
        try:
            lines.append(json.loads(raw))
        except json.JSONDecodeError:
            lines.append({"raw": raw})
    print(json.dumps({"exit": done.returncode, "stdout": lines, "stdout_text": text_out,
                      "stderr_text": done.stderr.decode("utf-8", "replace")}))


if __name__ == "__main__":
    main()
