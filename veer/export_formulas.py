"""Export one readable program for every distinct function in the 1.1 catalogue."""

import json
from pathlib import Path

from veer.formula import display, extended_nursery


def export(path):
    rows = [
        {"code": code, "expression": display(code), "law": f"{law:032b}"}
        for law, code in extended_nursery()
    ]
    path.write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    export(parser.parse_args().output)
