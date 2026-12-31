"""Выгрузка эталона модели Ф0 для эмулятора Triada Silicon PCB: emulator/src/data/phi0Golden.json.

Эталон считает сама модель Ф0 (triada.isa.Machine, triada.ring.Ring), эмулятор только сверяется с ним.
Запуск из app: python export_golden.py
"""

import json
import random
from pathlib import Path

from triada.isa import Machine, Program
from triada.programs import FIGURE8_DIVISION, KILBURN_RING, figure8_data, kilburn_data
from triada.ring import Ring

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "emulator" / "src" / "data" / "phi0Golden.json"
SEED = 20261031
LIVE = {"kilburn": range(2, 41), "figure8": range(2, 201)}  # то, что эмулятор гоняет при каждом пересчёте платы
RESEARCH = {"figure8": (262144, 262143, 255255, 262139)}  # только в тестах эмулятора: 74 761 шаг


def case(name, source, make, n, live, ring=None, limit=50_000_000):
    data = make(n)
    r = Machine(ring or Ring(32), max_steps=limit).run(Program(source), data)
    return {"program": name, "N": n, "live": live, "data": data, "status": r.status, "steps": r.steps,
            "answer": r.answer, "acc": r.acc, "memory": r.memory}


def main():
    cases = []
    for n in LIVE["kilburn"]:
        cases.append(case("kilburn", KILBURN_RING, kilburn_data, n, True))
    for n in LIVE["figure8"]:
        cases.append(case("figure8", FIGURE8_DIVISION, figure8_data, n, True))
    for n in RESEARCH["figure8"]:
        cases.append(case("figure8", FIGURE8_DIVISION, figure8_data, n, False))
    trap = case("kilburn", KILBURN_RING, kilburn_data, 64, False, Ring(32, canonical_zero=False), 20_000)
    trap["canonical_zero"] = False
    rng, r64, m64 = random.Random(SEED), Ring(64), (1 << 64) - 1
    edges = [(m64 - 1, 1), (m64, 0), (m64, m64), (0, 0), (1, m64 - 1), (1 << 63, 1 << 63), (m64 - 5, 5)]
    pairs = edges + [(rng.getrandbits(64), rng.getrandbits(64)) for _ in range(300)]
    ring64 = [[hex(a), hex(b), hex(r64.add(a, b))] for a, b in pairs]
    golden = {
        "source": "модель Ф0: triada.isa.Machine, Ring(32, canonical_zero=True); выгружено app/export_golden.py",
        "programs": {"kilburn": KILBURN_RING, "figure8": FIGURE8_DIVISION},
        "cases": cases, "trap": trap, "ring64": ring64, "seed": SEED,
    }
    OUT.write_text(json.dumps(golden, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    live = [c for c in cases if c["live"]]
    print(f"{OUT}: случаев {len(cases)} (живой набор {len(live)}, шагов {sum(c['steps'] for c in live)}), пар кольца 64 бита {len(ring64)}")


if __name__ == "__main__":
    main()
