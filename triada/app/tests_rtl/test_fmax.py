"""Тесты замера частоты (fmax.py): обёртка с регистрами и разбор журнала nextpnr.

Запуск: ..\\.venv\\Scripts\\python -m unittest discover -s tests_rtl
Сам nextpnr здесь не запускается: полный замер — `python -m triada_rtl.fmax`.
Один тест синтезирует маленькую обёртку в build/faulttest и проверяет, что регистры и логика не пропали.
"""

import json
import unittest

from amaranth.sim import Simulator

from triada.ring import Ring
from triada_rtl.blocks import Ctz, RingAdder
from triada_rtl.fmax import Registered, designs, parse_log
from triada_rtl.synth import synthesize
from triada_rtl.toolchain import BUILD

SAMPLE = """Info: Max frequency for clock 'clk$SB_IO_IN_$glb_clk': 133.40 MHz (PASS at 12.00 MHz)
Info:      ICESTORM_LC:   500/ 7680     6%
Info: Max frequency for clock 'clk$SB_IO_IN_$glb_clk': 187.65 MHz (FAIL at 200.00 MHz)
Info:      ICESTORM_LC:   512/ 7680     6%
"""


async def pulse(ctx, dut):
    ctx.set(dut.clk, 1)
    await ctx.delay(1e-6)
    ctx.set(dut.clk, 0)
    await ctx.delay(1e-6)


class RegisteredTest(unittest.TestCase):
    def test_ports_are_inner_ports_plus_clock(self):
        wrapped = Registered(Ctz(8))
        self.assertEqual(set(wrapped.signature.members.keys()), {"clk", "a", "count"})

    def test_result_appears_after_two_clock_pulses(self):
        ring = Ring(8)
        dut = Registered(RingAdder(8))
        pairs = [(5, ring.neg(5)), (200, 100), (255, 1), (0, 0)]
        got = []
        sim = Simulator(dut)

        async def bench(ctx):
            for a, b in pairs:
                ctx.set(dut.a, a)
                ctx.set(dut.b, b)
                await pulse(ctx, dut)
                await pulse(ctx, dut)
                got.append(ctx.get(dut.s))

        sim.add_testbench(bench)
        sim.run()
        self.assertEqual(got, [ring.add(a, b) for a, b in pairs])

    def test_output_is_registered_not_combinational(self):
        dut = Registered(RingAdder(8))
        seen = []
        sim = Simulator(dut)

        async def bench(ctx):
            ctx.set(dut.a, 3)
            ctx.set(dut.b, 4)
            await ctx.delay(1e-6)
            seen.append(ctx.get(dut.s))  # без фронта такта выход не меняется
            await pulse(ctx, dut)
            await pulse(ctx, dut)
            seen.append(ctx.get(dut.s))

        sim.add_testbench(bench)
        sim.run()
        self.assertEqual(seen, [0, 7])

    def test_synthesized_wrapper_keeps_flops_and_logic(self):
        """Регression: без порта clk Yosys выбрасывал регистры и логику (LUT4 0, триггеров 0)."""
        res = synthesize("faulttest_fmax_adder8", Registered(RingAdder(8)), BUILD / "faulttest")
        self.assertGreater(res["ice40_lut4"], 0)
        flops = sum(v for k, v in res["ice40_other"].items() if k.startswith("SB_DFF"))
        self.assertEqual(flops, 8 + 8 + 8)  # входы a и b и выход s
        ports = json.loads((BUILD / "faulttest_fmax_adder8.ice40.json").read_text(encoding="utf-8"))["modules"]["faulttest_fmax_adder8"]["ports"]
        self.assertIn("clk", ports)


class ParseTest(unittest.TestCase):
    def test_last_match_is_used(self):
        res = parse_log(SAMPLE)
        self.assertEqual(res["fmax"], 187.65)
        self.assertFalse(res["target_met"])
        self.assertEqual((res["lc_used"], res["lc_total"]), (512, 7680))

    def test_empty_log(self):
        self.assertEqual(parse_log("Info: nothing here"), {})


class DesignListTest(unittest.TestCase):
    def test_every_block_has_triada_entry_and_crashing_baseline_is_skipped(self):
        items = designs()
        keys = {k for k, tag, *_ in items if tag == "Триада"}
        self.assertEqual(keys, {"ring_adder32", "fold32_k16", "nfold32_k16", "to_rns32", "fold_sieve32", "center_check32"})
        self.assertNotIn("fmax_base_fold_sieve32_formula", {stem for *_, stem, _ in items})


if __name__ == "__main__":
    unittest.main()
