"""Тесты симулятора схемы после синтеза (triada_rtl.gatesim).

Запуск из папки app: ..\\.venv\\Scripts\\python -m unittest tests_rtl.test_gatesim -v
Временные файлы — в build/t_gatesim_* (папка сборки, не в git).
"""

import itertools
import json
import random
import unittest

from amaranth.back import rtlil

from triada.ring import Ring
from triada_rtl import gatesim
from triada_rtl.blocks import Ctz, RingAdder
from triada_rtl.gatesim import CHUNK, Netlist, _pack, _unpack
from triada_rtl.toolchain import BUILD, run_yosys

CASES = BUILD / "t_gatesim_cases"
TOP = "00000000000000000000000000000001"

# Смысл ячеек записан заново по Yosys (simcells.v) и iCE40 (cells_sim.v) на отдельных битах,
# а не побитово-параллельно, как в gatesim: так тест не повторяет проверяемые формулы.
REFERENCE = {
    "$_BUF_": (("A",), lambda a: a),
    "$_NOT_": (("A",), lambda a: 1 - a),
    "$_AND_": (("A", "B"), lambda a, b: a & b),
    "$_NAND_": (("A", "B"), lambda a, b: 1 - (a & b)),
    "$_OR_": (("A", "B"), lambda a, b: a | b),
    "$_NOR_": (("A", "B"), lambda a, b: 1 - (a | b)),
    "$_XOR_": (("A", "B"), lambda a, b: a ^ b),
    "$_XNOR_": (("A", "B"), lambda a, b: 1 - (a ^ b)),
    "$_ANDNOT_": (("A", "B"), lambda a, b: a & (1 - b)),
    "$_ORNOT_": (("A", "B"), lambda a, b: a | (1 - b)),
    "$_MUX_": (("A", "B", "S"), lambda a, b, s: b if s else a),
    "$_NMUX_": (("A", "B", "S"), lambda a, b, s: 1 - (b if s else a)),
    "$_AOI3_": (("A", "B", "C"), lambda a, b, c: 1 - ((a & b) | c)),
    "$_OAI3_": (("A", "B", "C"), lambda a, b, c: 1 - ((a | b) & c)),
    "$_AOI4_": (("A", "B", "C", "D"), lambda a, b, c, d: 1 - ((a & b) | (c & d))),
    "$_OAI4_": (("A", "B", "C", "D"), lambda a, b, c, d: 1 - ((a | b) & (c | d))),
    "SB_CARRY": (("I0", "I1", "CI"), lambda a, b, c: (a & b) | ((a | b) & c)),
}
OUTPUT_PIN = {"SB_CARRY": "CO", "SB_LUT4": "O"}
LUT_PINS = ("I0", "I1", "I2", "I3")


def write_netlist(name, module, top=True):
    """Нетлист из одного модуля в формате write_json -> build/t_gatesim_cases/{name}.json."""
    CASES.mkdir(parents=True, exist_ok=True)
    module = dict(module, attributes={"top": TOP} if top else {})
    path = CASES / f"{name}.json"
    path.write_text(json.dumps({"modules": {name: module}}), encoding="utf-8")
    return path


def cell(kind, connections, parameters=None):
    return {"type": kind, "parameters": parameters or {}, "connections": connections}


def single_cell(kind, pins, parameters=None):
    """Модуль из одной ячейки: вход ячейки p — однобитный вход модуля p, выход ячейки — выход y."""
    ports = {p: {"direction": "input", "bits": [2 + k]} for k, p in enumerate(pins)}
    out = 2 + len(pins)
    ports["y"] = {"direction": "output", "bits": [out]}
    connections = {p: [2 + k] for k, p in enumerate(pins)}
    connections[OUTPUT_PIN.get(kind, "Y")] = [out]
    return {"ports": ports, "cells": {"c": cell(kind, connections, parameters)}, "netnames": {}}


def truth_table(net, pins):
    """Все сочетания входов: строки (по порядку pins) и ответ схемы на выходе y."""
    rows = list(itertools.product((0, 1), repeat=len(pins)))
    got = net.run({p: [row[k] for row in rows] for k, p in enumerate(pins)})["y"]
    return rows, got


def wide_module(width):
    """x = a ^ b (вентили), n = ~a (вентили), p = a (провод без ячеек), k = константы 1, 0, 1."""
    a = list(range(2, 2 + width))
    b = [w + width for w in a]
    x = [w + 2 * width for w in a]
    n = [w + 3 * width for w in a]
    cells = {}
    for j in range(width):
        cells[f"x{j}"] = cell("$_XOR_", {"A": [a[j]], "B": [b[j]], "Y": [x[j]]})
        cells[f"n{j}"] = cell("$_NOT_", {"A": [a[j]], "Y": [n[j]]})
    ports = {
        "a": {"direction": "input", "bits": a},
        "b": {"direction": "input", "bits": b},
        "x": {"direction": "output", "bits": x},
        "n": {"direction": "output", "bits": n},
        "p": {"direction": "output", "bits": a},
        "k": {"direction": "output", "bits": ["1", "0", "1"]},
    }
    return {"ports": ports, "cells": cells, "netnames": {}}


def two_ports(cells, extra_inputs=()):
    """Модуль: вход a (провод 2), входы из extra_inputs, выход y (провод 3)."""
    ports = {"a": {"direction": "input", "bits": [2]}, "y": {"direction": "output", "bits": [3]}}
    for name, net in extra_inputs:
        ports[name] = {"direction": "input", "bits": [net]}
    return {"ports": ports, "cells": cells, "netnames": {}}


class CellTest(unittest.TestCase):
    """Каждая ячейка: полная таблица истинности против определения Yosys / iCE40."""

    def test_reference_covers_all_gates(self):
        self.assertEqual(set(gatesim._GATES), set(REFERENCE))

    def test_gates(self):
        for kind, (pins, func) in REFERENCE.items():
            with self.subTest(kind=kind):
                net = Netlist(write_netlist("cell_" + kind.strip("$_"), single_cell(kind, pins)))
                rows, got = truth_table(net, pins)
                self.assertEqual(got, [func(*row) for row in rows])

    def test_lut4(self):
        rng = random.Random(4)
        inits = [0, 0xFFFF, 0x6996, 0x8000, 0xFFFE, 0xCAFE] + [1 << j for j in range(16)]
        inits += [rng.getrandbits(16) for _ in range(40)]
        for init in inits:
            for param in (format(init, "016b"), init):  # строка битов (старший первым), как пишет Yosys, и целое
                with self.subTest(init=f"{init:04x}", param=type(param).__name__):
                    net = Netlist(write_netlist("cell_lut4", single_cell("SB_LUT4", LUT_PINS, {"LUT_INIT": param})))
                    rows, got = truth_table(net, LUT_PINS)
                    want = [init >> (i3 * 8 + i2 * 4 + i1 * 2 + i0) & 1 for i0, i1, i2, i3 in rows]
                    self.assertEqual(got, want)

    def test_lut4_default_init(self):
        """Без LUT_INIT действует значение по умолчанию из cells_sim.v: 0."""
        net = Netlist(write_netlist("cell_lut4_default", single_cell("SB_LUT4", LUT_PINS)))
        self.assertEqual(truth_table(net, LUT_PINS)[1], [0] * 16)

    def test_lut4_undefined_init(self):
        with self.assertRaises(ValueError):
            Netlist(write_netlist("cell_lut4_x", single_cell("SB_LUT4", LUT_PINS, {"LUT_INIT": "000000000000000x"})))


class PackTest(unittest.TestCase):
    """Перекладка векторов в столбцы битов и обратно."""

    def test_orientation(self):
        # бит v столбца j = бит j вектора v
        self.assertEqual(_pack([0b01, 0b10, 0b11], 2), [0b101, 0b110])
        self.assertEqual(_unpack([0b101, 0b110], 3), [1, 2, 3])

    def test_round_trip(self):
        rng = random.Random(7)
        for width in (1, 7, 32, 33, 64):
            for count in (1, CHUNK - 1, CHUNK, CHUNK + 1, 3 * CHUNK + 5):
                with self.subTest(width=width, count=count):
                    values = [rng.getrandbits(width) for _ in range(count)]
                    values[0], values[-1] = (1 << width) - 1, 0  # края диапазона
                    columns = _pack(values, width)
                    self.assertEqual(len(columns), width)
                    self.assertTrue(all(c >> count == 0 for c in columns))
                    self.assertEqual(_unpack(columns, count), values)

    def test_out_of_range(self):
        for values, width in (([4], 2), ([1 << 32], 32), ([-1], 8)):
            with self.subTest(values=values, width=width), self.assertRaises(ValueError):
                _pack(values, width)


class RunTest(unittest.TestCase):
    """Netlist.run: порции по CHUNK векторов, провода без ячеек, константы, проверка входов."""

    def test_chunks(self):
        rng = random.Random(11)
        cases = [(w, CHUNK + 1) for w in (1, 7, 32, 33, 64)]
        cases += [(33, c) for c in (1, CHUNK - 1, CHUNK, 3 * CHUNK + 5)]
        for width, count in cases:
            with self.subTest(width=width, count=count):
                net = Netlist(write_netlist(f"wide{width}", wide_module(width)))
                mask = (1 << width) - 1
                a = [rng.getrandbits(width) for _ in range(count)]
                b = [rng.getrandbits(width) for _ in range(count)]
                a[-1], b[-1] = mask, 0
                out = net.run({"a": a, "b": b})
                self.assertEqual(out["x"], [u ^ v for u, v in zip(a, b)])
                self.assertEqual(out["n"], [u ^ mask for u in a])
                self.assertEqual(out["p"], a)
                self.assertEqual(out["k"], [0b101] * count)

    def test_empty_run(self):
        net = Netlist(write_netlist("wide7", wide_module(7)))
        self.assertEqual(net.run({"a": [], "b": []}), {"x": [], "n": [], "p": [], "k": []})

    def test_bad_inputs(self):
        net = Netlist(write_netlist("wide7", wide_module(7)))
        cases = {
            "нет входа b": {"a": [1]},
            "лишний вход": {"a": [1], "b": [1], "c": [1]},
            "разная длина": {"a": [1, 2, 3], "b": [1, 2]},
            "шире порта": {"a": [128], "b": [0]},
            "отрицательное": {"a": [-1], "b": [0]},
        }
        for title, vectors in cases.items():
            with self.subTest(title), self.assertRaises(ValueError):
                net.run(vectors)


class ErrorTest(unittest.TestCase):
    """Неправильные нетлисты должны давать ошибку, а не тихо неверный ответ."""

    def assert_build_fails(self, name, module, top=True):
        with self.assertRaises(ValueError):
            Netlist(write_netlist(name, module, top=top))

    def assert_run_fails(self, name, module):
        net = Netlist(write_netlist(name, module))
        with self.assertRaises(ValueError):
            net.run({p: [0, 1] for p in net.inputs})

    def test_unknown_cell(self):
        self.assert_build_fails("err_unknown", two_ports({"c": cell("$_DFF_P_", {"C": [2], "D": [2], "Q": [3]})}))

    def test_unconnected_input(self):
        self.assert_build_fails("err_unconnected", two_ports({"c": cell("$_AND_", {"A": [2], "Y": [3]})}))

    def test_undriven_net(self):
        self.assert_run_fails("err_undriven", two_ports({"c": cell("$_AND_", {"A": [2], "B": [9], "Y": [3]})}))

    def test_two_cells_one_net(self):
        cells = {"c1": cell("$_NOT_", {"A": [2], "Y": [3]}), "c2": cell("$_BUF_", {"A": [2], "Y": [3]})}
        self.assert_build_fails("err_two_cells", two_ports(cells))

    def test_cell_drives_input_port(self):
        # ячейка c1 питает провод входа a: без проверки она тихо подменила бы значение входа
        cells = {"c1": cell("$_NOT_", {"A": [4], "Y": [2]}), "c2": cell("$_BUF_", {"A": [2], "Y": [3]})}
        self.assert_build_fails("err_drives_input", two_ports(cells, extra_inputs=[("b", 4)]))

    def test_cell_drives_constant(self):
        # выход на константу "0" испортил бы все константы схемы
        cells = {"c1": cell("$_NOT_", {"A": [2], "Y": ["0"]}), "c2": cell("$_OR_", {"A": [2], "B": ["0"], "Y": [3]})}
        self.assert_build_fails("err_drives_const", two_ports(cells))

    def test_loop(self):
        cells = {"c1": cell("$_NOT_", {"A": [5], "Y": [6]}), "c2": cell("$_AND_", {"A": [2], "B": [6], "Y": [5]}),
                 "c3": cell("$_BUF_", {"A": [6], "Y": [3]})}
        self.assert_build_fails("err_loop", two_ports(cells))

    def test_self_loop(self):
        self.assert_build_fails("err_self_loop", two_ports({"c": cell("$_AND_", {"A": [2], "B": [3], "Y": [3]})}))

    def test_undefined_constant_input(self):
        self.assert_run_fails("err_x_input", two_ports({"c": cell("$_AND_", {"A": [2], "B": ["x"], "Y": [3]})}))

    def test_undefined_constant_output(self):
        module = two_ports({"c": cell("$_NOT_", {"A": [2], "Y": [4]})})
        module["ports"]["y"]["bits"] = ["x"]
        self.assert_run_fails("err_x_output", module)

    def test_no_top(self):
        self.assert_build_fails("err_no_top", two_ports({"c": cell("$_NOT_", {"A": [2], "Y": [3]})}), top=False)


def synthesize(name, dut):
    """RTLIL из Amaranth -> Yosys synth и synth_ice40 -> JSON-нетлисты в build."""
    (BUILD / f"{name}.il").write_text(rtlil.convert(dut, name=name, emit_src=False), encoding="utf-8", newline="\n")
    run_yosys(f"read_rtlil /work/{name}.il; synth -flatten -top {name}; write_json /work/{name}.gates.json")
    run_yosys(f"read_rtlil /work/{name}.il; synth_ice40 -top {name}; write_json /work/{name}.ice40.json")
    return {kind: BUILD / f"{name}.{kind}.json" for kind in ("gates", "ice40")}


class YosysNetlistTest(unittest.TestCase):
    """Настоящие нетлисты Yosys (synth и synth_ice40): полный перебор 8-битных входов против модели Ф0."""

    @classmethod
    def setUpClass(cls):
        cls.ring8 = synthesize("t_gatesim_ring8", RingAdder(8))
        cls.ctz8 = synthesize("t_gatesim_ctz8", Ctz(8))

    def check_kinds(self, kind, net):
        types = set(net.cell_types)
        if kind == "gates":
            self.assertTrue(types and all(t.startswith("$_") for t in types), types)
        else:
            self.assertIn("SB_LUT4", types)
            self.assertLessEqual(types, {"SB_LUT4", "SB_CARRY"})

    def test_ring_adder8_all_pairs(self):
        name, ring = "t_gatesim_ring8", Ring(8)
        pairs = [(a, b) for a in range(256) for b in range(256)]
        want = [ring.add(a, b) for a, b in pairs]
        inputs = {"a": [a for a, _ in pairs], "b": [b for _, b in pairs]}
        for kind, path in self.ring8.items():
            with self.subTest(kind=kind):
                net = Netlist(path)  # верхний модуль — по атрибуту top
                self.assertEqual(net.top, name)
                self.check_kinds(kind, net)
                got = net.run(inputs)["s"]
                self.assertEqual(len(got), len(pairs))
                self.assertEqual(sum(g != w for g, w in zip(got, want)), 0)
        self.assertIn("SB_CARRY", Netlist(self.ring8["ice40"]).cell_types)

    def test_ctz8_all_words(self):
        name, ring = "t_gatesim_ctz8", Ring(8)
        for kind, path in self.ctz8.items():
            with self.subTest(kind=kind):
                net = Netlist(path, top=name)
                self.check_kinds(kind, net)
                self.assertEqual(net.run({"a": list(range(256))})["count"], [ring.ctz(a) for a in range(256)])

    def test_corrupted_netlist_is_caught(self):
        """Контроль: испорченная ячейка даёт расхождения, симулятор не проходит «вслепую»."""
        name, ring = "t_gatesim_ring8", Ring(8)
        pairs = [(a, b) for a in range(256) for b in range(256)]
        want = [ring.add(a, b) for a, b in pairs]
        for kind, path in self.ring8.items():
            with self.subTest(kind=kind):
                data = json.loads(path.read_text(encoding="utf-8"))
                cells = data["modules"][name]["cells"]
                if kind == "gates":
                    victim = next(c for c in cells.values() if c["type"] == "$_AND_")
                    victim["type"] = "$_NAND_"
                else:
                    victim = next(c for c in cells.values() if c["type"] == "SB_LUT4")
                    init = victim["parameters"]["LUT_INIT"]
                    victim["parameters"]["LUT_INIT"] = "".join("1" if ch == "0" else "0" for ch in init)
                bad_path = BUILD / f"{name}.{kind}.bad.json"
                bad_path.write_text(json.dumps(data), encoding="utf-8")
                got = Netlist(bad_path, top=name).run({"a": [a for a, _ in pairs], "b": [b for _, b in pairs]})["s"]
                self.assertGreater(sum(g != w for g, w in zip(got, want)), 0)


if __name__ == "__main__":
    unittest.main()
