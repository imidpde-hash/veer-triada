"""Быстрые тесты формальной проверки. Запуск: ..\\.venv\\Scripts\\python -m unittest tests_rtl.test_formal"""

import json
import re
import shutil
import unittest

from amaranth.back import rtlil

from triada_rtl.blocks import RingAdder
from triada_rtl.formal import _classify, _run, prove_netlist, prove_text
from triada_rtl.toolchain import BUILD, run_yosys

NAME, STEM = "ring_adder8", "t_formal_ring_adder8"

SPEC8 = (
    "module spec(input [7:0] a, input [7:0] b, output [7:0] s);\n"
    "  wire [8:0] t = {1'b0, a} + {1'b0, b};\n"
    "  assign s = (t >= 9'd510) ? t - 9'd510 : (t >= 9'd255) ? t - 9'd255 : t;\n"
    "endmodule\n"
)
SPEC8_NO_CANON = SPEC8.replace("(t >= 9'd255)", "(t > 9'd255)")  # «−0» не гасится: при a + b = 255 даёт 255

OK_LOG = "Solving problem with 9440 variables and 28015 clauses..\nSAT proof finished - no model found: SUCCESS!\n"
FAIL_LOG = (
    "Import proof-constraint: \\gold_s = \\gate_s\n"
    "Solving problem with 9408 variables and 27919 clauses..\n"
    "SAT proof finished - model found: FAIL!\n\n"
    "  Signal Name             Dec       Hex                                 Bin\n"
    "  --------------- ----------- --------- -----------------------------------\n"
    "  \\in_x               -131072  fffe0000    11111111111111100000000000000000\n"
)


class ClassifyTest(unittest.TestCase):
    def test_outcomes(self):
        self.assertEqual(_classify(0, OK_LOG * 2, 2), ("proved", ""))
        self.assertEqual(_classify(0, OK_LOG, 2)[0], "error")  # доказана не каждая задача
        self.assertEqual(_classify(0, OK_LOG, 0)[0], "error")  # пустое доказательство не считается
        status, detail = _classify(1, FAIL_LOG + "ERROR: Called with -verify and proof did fail!\n", 1)
        self.assertEqual(status, "fail")
        self.assertIn("in_x = 0xfffe0000", detail)
        self.assertIn("gold_s = \\gate_s", detail)
        status, detail = _classify(1, "Caused by:\n    wasm trap: call stack exhausted\n", 1)
        self.assertEqual(status, "error")
        self.assertIn("WebAssembly", detail)
        # слово -timeout в эхо команды не делает исход «timeout»
        self.assertEqual(_classify(1, "-- Running command `sat -timeout 2 miter' --\nERROR: x\n", 1)[0], "error")


class ProofTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (BUILD / f"{STEM}.il").write_text(rtlil.convert(RingAdder(8), name=NAME, emit_src=False), encoding="utf-8", newline="\n")
        (BUILD / "t_formal_gates.abc").write_text("strash; dc2; dretime; strash; &get -n; &nf; &put\n", newline="\n")
        (BUILD / "t_formal_lut4.abc").write_text("strash; dc2; dretime; strash; if; lutpack -S 1\n", newline="\n")
        run_yosys(f"read_rtlil /work/{STEM}.il; hierarchy -top {NAME}; proc; flatten; opt; write_verilog -noattr /work/{STEM}.v")
        run_yosys("; ".join([f"read_verilog /work/{STEM}.v", f"synth -flatten -top {NAME} -noabc",
                             "abc -script /work/t_formal_gates.abc", "opt -fast", "check -assert",
                             f"write_json /work/{STEM}.gates.json"]))
        run_yosys("; ".join([f"read_verilog /work/{STEM}.v", f"synth_ice40 -top {NAME} -run begin:map_luts",
                             "check -latchonly -assert", "techmap -map +/ice40/latches_map.v",
                             "abc -lut 4 -script /work/t_formal_lut4.abc", "ice40_wrapcarry -unwrap",
                             "techmap -map +/ice40/ff_map.v", "clean", "opt_lut -tech ice40",
                             f"synth_ice40 -top {NAME} -run map_cells:", f"write_json /work/{STEM}.ice40.json"]))

    def test_spec_proved(self):
        self.assertEqual(prove_text(NAME, SPEC8, 120, stem=STEM)["status"], "proved")

    def test_spec_negative_control(self):
        r = prove_text(NAME, SPEC8_NO_CANON, 120, stem=STEM)
        self.assertEqual(r["status"], "fail")
        a, b = (int(re.search(rf"in_{p} = 0x([0-9a-f]+)", r["detail"]).group(1), 16) for p in "ab")
        self.assertEqual(a + b, 255)  # контрпример — ровно ловушка «−0»

    def test_netlists_proved(self):
        for kind in ("gates", "ice40"):
            with self.subTest(kind=kind):
                self.assertEqual(prove_netlist(NAME, kind, 120, stem=STEM)["status"], "proved")

    def test_broken_netlist_fails(self):
        bad = "t_formal_bad_ring_adder8"
        shutil.copyfile(BUILD / f"{STEM}.v", BUILD / f"{bad}.v")
        data = json.loads((BUILD / f"{STEM}.gates.json").read_text(encoding="utf-8"))
        swap = {"$_XOR_": "$_XNOR_", "$_XNOR_": "$_XOR_", "$_AND_": "$_OR_", "$_OR_": "$_AND_", "$_NAND_": "$_NOR_"}
        cell = next(c for c in data["modules"][NAME]["cells"].values() if c["type"] in swap)
        cell["type"] = swap[cell["type"]]  # одна ячейка заменена — схема должна разойтись с исходной
        (BUILD / f"{bad}.gates.json").write_text(json.dumps(data), encoding="utf-8", newline="\n")
        r = prove_netlist(NAME, "gates", 120, stem=bad)
        self.assertEqual(r["status"], "fail")
        self.assertIn("контрпример", r["detail"])

    def test_timeout(self):
        (BUILD / "t_formal_mul.v").write_text(
            "module gold(input [19:0] a, input [19:0] b, output [39:0] y); assign y = a * b; endmodule\n"
            "module gate(input [19:0] a, input [19:0] b, output [39:0] y); assign y = b * a; endmodule\n",
            encoding="utf-8", newline="\n")
        script = ["read_verilog /work/t_formal_mul.v", "proc", "miter -equiv -flatten -make_outputs gold gate miter",
                  "hierarchy -top miter", "sat -verify -prove gold_y gate_y -timeout 1 miter"]
        r = _run(script, 1, 5, "t_formal_mul.log")  # sat -timeout в сборке YoWASP не срабатывает: держит внешний предел
        self.assertEqual(r["status"], "timeout")
        self.assertIn("0 из 1", r["detail"])


if __name__ == "__main__":
    unittest.main()
