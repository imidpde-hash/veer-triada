import unittest

from triada.timing import RING_1948, RING_X1E6, SSEM_1948, TRIADA_X1E6, nuclear_trigger_budget


class TimingTest(unittest.TestCase):
    def test_instruction_times(self):
        self.assertAlmostEqual(SSEM_1948.instr_s * 1e3, 1.224, places=9)
        self.assertAlmostEqual(RING_1948.instr_s * 1e3, 1.088, places=9)
        self.assertAlmostEqual(RING_X1E6.instr_s * 1e9, 1.088, places=9)
        self.assertAlmostEqual(TRIADA_X1E6.instr_s * 1e12, 272.0, places=6)

    def test_nuclear_trigger_budget(self):
        b = {k: v * 1e12 for k, v in nuclear_trigger_budget().items()}
        self.assertAlmostEqual(b["sync"], 45.3333, places=3)
        self.assertAlmostEqual(b["execute"], 280.5, places=6)
        self.assertAlmostEqual(b["vote"], 8.5, places=6)
        self.assertAlmostEqual(b["verify"], 272.0, places=6)
        self.assertAlmostEqual(b["total"], 606.3333, places=3)

    def test_kilburn_on_ring_1948(self):
        self.assertAlmostEqual(RING_1948.time(1_966_082), 2139.097216, places=6)


if __name__ == "__main__":
    unittest.main()
