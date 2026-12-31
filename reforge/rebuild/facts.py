"""Runs inside the offline container: the yes/no facts of each input, without the original program.

A fact is a Python expression over the arguments `a`; an input for which one cannot be worked out has none.
"""
import json
import re
import sys

units = {key: [compile(fact, f"fact of {key}", "eval") for fact in unit["facts"]]
         for key, unit in json.loads(sys.argv[1]).items()}
for line in sys.stdin:
    case = json.loads(line)
    try:
        bits = [int(bool(eval(fact, {"re": re, "a": case["args"]}))) for fact in units[case["unit"]]]
    except Exception:
        bits = None
    print(json.dumps(bits))
