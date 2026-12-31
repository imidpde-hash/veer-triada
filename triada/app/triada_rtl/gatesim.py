"""Независимая симуляция схемы после синтеза (JSON-нетлист Yosys).

Схема после `synth` (простые вентили Yosys) или `synth_ice40` (SB_LUT4,
SB_CARRY) считается в Python побитово-параллельно: каждый провод — целое
число, бит v которого — значение провода на векторе v. Один проход по схеме
считает тысячи векторов сразу. Симулятор Amaranth здесь не участвует, поэтому
проверяется сама собранная из вентилей схема, а не её исходное описание.

Смысл ячеек — по описаниям Yosys (simcells.v) и iCE40 (cells_sim.v).
"""

import json
from collections import defaultdict
from pathlib import Path

__all__ = ["Netlist", "CHUNK"]

CHUNK = 8192  # векторов за проход

_GATES = {  # тип: (входы, функция от маски m и входов)
    "$_BUF_": (("A",), lambda m, a: a),
    "$_NOT_": (("A",), lambda m, a: a ^ m),
    "$_AND_": (("A", "B"), lambda m, a, b: a & b),
    "$_NAND_": (("A", "B"), lambda m, a, b: (a & b) ^ m),
    "$_OR_": (("A", "B"), lambda m, a, b: a | b),
    "$_NOR_": (("A", "B"), lambda m, a, b: (a | b) ^ m),
    "$_XOR_": (("A", "B"), lambda m, a, b: a ^ b),
    "$_XNOR_": (("A", "B"), lambda m, a, b: a ^ b ^ m),
    "$_ANDNOT_": (("A", "B"), lambda m, a, b: a & (b ^ m)),
    "$_ORNOT_": (("A", "B"), lambda m, a, b: a | (b ^ m)),
    "$_MUX_": (("A", "B", "S"), lambda m, a, b, s: (a & (s ^ m)) | (b & s)),
    "$_NMUX_": (("A", "B", "S"), lambda m, a, b, s: ((a & (s ^ m)) | (b & s)) ^ m),
    "$_AOI3_": (("A", "B", "C"), lambda m, a, b, c: ((a & b) | c) ^ m),
    "$_OAI3_": (("A", "B", "C"), lambda m, a, b, c: ((a | b) & c) ^ m),
    "$_AOI4_": (("A", "B", "C", "D"), lambda m, a, b, c, d: ((a & b) | (c & d)) ^ m),
    "$_OAI4_": (("A", "B", "C", "D"), lambda m, a, b, c, d: ((a | b) & (c | d)) ^ m),
    "SB_CARRY": (("I0", "I1", "CI"), lambda m, a, b, c: (a & b) | ((a | b) & c)),
}
_OUTPUT = {"SB_CARRY": "CO", "SB_LUT4": "O"}  # у остальных ячеек выход Y
_SKIP = {"$scopeinfo"}  # служебные ячейки без логики


def _param(value) -> int:
    if isinstance(value, int):
        return value
    if set(value) - {"0", "1"}:
        raise ValueError(f"параметр с неопределёнными битами: {value}")
    return int(value, 2)


def _lut4(m, init, i0, i1, i2, i3):
    """O = LUT_INIT[{I3, I2, I1, I0}], дерево мультиплексоров как в cells_sim.v."""
    values = [m if init >> j & 1 else 0 for j in range(16)]
    for sel in (i3, i2, i1, i0):
        half = len(values) // 2
        values = [(values[j] & (sel ^ m)) | (values[j + half] & sel) for j in range(half)]
    return values[0]


def _pack(values, width):
    """Список чисел -> список из width целых: бит v числа j — бит j вектора v."""
    if any(v < 0 or v >> width for v in values):
        raise ValueError(f"значение не помещается в {width} бит")
    text = [format(v, f"0{width}b") for v in reversed(values)]  # старший бит первым, вектор 0 справа
    return [int("".join(t[width - 1 - j] for t in text), 2) for j in range(width)]


def _unpack(columns, count):
    rows = [format(c, f"0{count}b")[::-1] for c in reversed(columns)]  # старший бит первым
    return [int("".join(r[v] for r in rows), 2) if rows else 0 for v in range(count)]


class Netlist:
    """Комбинационная схема из JSON Yosys (write_json)."""

    def __init__(self, path, top=None):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        modules = data["modules"]
        if top is None:
            tops = [name for name, mod in modules.items() if int(mod.get("attributes", {}).get("top", "0"), 2)]
            if len(tops) != 1:
                raise ValueError(f"{path}: верхний модуль не определён (атрибут top у {len(tops)} модулей)")
            top = tops[0]
        module = modules[top]
        self.path, self.top = Path(path), top
        self.inputs = {p: d["bits"] for p, d in module["ports"].items() if d["direction"] == "input"}
        self.outputs = {p: d["bits"] for p, d in module["ports"].items() if d["direction"] == "output"}
        input_nets = {net for bits in self.inputs.values() for net in bits}
        self.cell_types = defaultdict(int)
        cells = []
        for name, cell in module["cells"].items():
            kind = cell["type"]
            if kind in _SKIP:
                continue
            self.cell_types[kind] += 1
            conns = cell["connections"]
            if kind == "SB_LUT4":  # без LUT_INIT — 0, как в cells_sim.v
                pins, init = ("I0", "I1", "I2", "I3"), _param(cell.get("parameters", {}).get("LUT_INIT", 0))
            elif kind in _GATES:
                pins, init = _GATES[kind][0], None
            else:
                raise ValueError(f"{path}: неизвестный тип ячейки {kind} ({name})")
            missing = [p for p in pins if p not in conns]
            if missing:
                raise ValueError(f"{path}: у ячейки {name} не подключены входы {missing}")
            (out,) = conns[_OUTPUT.get(kind, "Y")]
            if not isinstance(out, int) or out in input_nets:  # иначе ячейка тихо подменила бы вход или константу
                raise ValueError(f"{path}: выход ячейки {name} подключён к входу схемы или к константе ({out!r})")
            cells.append((kind, init, [conns[p][0] for p in pins], out))
        self.cells = self._order(cells)

    @staticmethod
    def _order(cells):
        """Порядок вычисления: каждая ячейка после тех, что питают её входы."""
        driver = {}
        for i, (_, _, _, out) in enumerate(cells):
            if out in driver:
                raise ValueError(f"провод {out} питают две ячейки")
            driver[out] = i
        waiting, users = [0] * len(cells), defaultdict(list)
        for i, (_, _, ins, _) in enumerate(cells):
            for net in ins:
                if net in driver:
                    waiting[i] += 1
                    users[driver[net]].append(i)
        order = [i for i, w in enumerate(waiting) if w == 0]
        for i in order:
            for j in users[i]:
                waiting[j] -= 1
                if waiting[j] == 0:
                    order.append(j)
        if len(order) != len(cells):
            raise ValueError("в схеме комбинационная петля")
        return [cells[i] for i in order]

    def run(self, vectors: dict) -> dict:
        """vectors: {вход: [значения]} -> {выход: [значения]}."""
        if set(vectors) != set(self.inputs):
            raise ValueError(f"нужны входы {sorted(self.inputs)}, даны {sorted(vectors)}")
        lengths = {len(v) for v in vectors.values()}
        if len(lengths) > 1:  # иначе короткий вход тихо дополнился бы нулями
            raise ValueError(f"у входов разное число векторов: {sorted(lengths)}")
        count = lengths.pop() if lengths else 0
        result = {p: [] for p in self.outputs}
        for start in range(0, count, CHUNK):
            part = self._run_chunk({p: v[start:start + CHUNK] for p, v in vectors.items()})
            for p in self.outputs:
                result[p].extend(part[p])
        return result

    def _run_chunk(self, vectors):
        count = len(next(iter(vectors.values())))
        m = (1 << count) - 1
        nets = {"0": 0, "1": m}
        for port, bits in self.inputs.items():
            for net, column in zip(bits, _pack(vectors[port], len(bits))):
                nets[net] = column

        def value(net):
            try:
                return nets[net]
            except KeyError:
                raise ValueError(f"провод {net!r} ничем не питается") from None

        for kind, init, ins, out in self.cells:
            args = [value(net) for net in ins]
            nets[out] = _lut4(m, init, *args) if kind == "SB_LUT4" else _GATES[kind][1](m, *args)
        return {port: _unpack([value(net) for net in bits], count) for port, bits in self.outputs.items()}
