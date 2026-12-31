"""Check the four original, independently computed output folders and write a summary."""

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

from reproduce import ROOT, SOURCES, compare, hashes


def collect(source, output):
    kit = "VEER-portable-1.1.zip"
    with ZipFile(source / kit) as bundle:
        if sorted(bundle.namelist()) != sorted(SOURCES):
            raise ValueError("Unexpected portable kit content")
        for name in SOURCES:
            if bundle.read(name) != (ROOT / name).read_bytes():
                raise ValueError(f"Different source in portable kit: {name}")
    runs = []
    for path, label, cpu in [
        ("Gaming", "Игровой ПК", "Intel Core i9-12900KF"),
        ("M8", "NUCBOX M8", "AMD Ryzen 5 PRO 6650H"),
        ("ASUS", "ASUS UX303LB", "Intel Core i5-5200U"),
        ("linux-run/Linux", "Игровой ПК · Docker", "Intel Core i9-12900KF"),
    ]:
        record = compare(source / path)
        runs.append({"label": label, "cpu": cpu, "match": True, **record})
    report = {"kit": hashes(source, [kit]), "runs": runs}
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    collect(options.source, options.output)
