"""Быстрые тесты частей прогона Ф1: окружение и контроль внесённой ошибкой."""

import json
import tempfile
import unittest
from pathlib import Path

from triada_rtl.gatesim import Netlist
from triada_rtl.toolchain import BUILD
from triada_rtl.verify import _mismatches, _mutant, check_environment


class VerifyPartsTest(unittest.TestCase):
    def test_environment_matches_lock(self):
        env = check_environment()
        # lock-файл разобран целиком: пустой разбор дал бы ложный «OK». 11 пакетов Ф1 + yowasp-nextpnr-ice40
        # (2026-10-31, install-check, разрешение Имре): тест упал на 11 != 12 — так проверка и должна замечать новый пакет.
        self.assertEqual(env["pinned"], 12)
        self.assertEqual(env["mismatched"], [])
        self.assertGreater(env["files"], 0)  # файлы пакетов действительно сверены по RECORD
        self.assertEqual(env["bad_files"], [])

    def test_mutant_is_detected(self):
        module = {
            "ports": {
                "a": {"direction": "input", "bits": [2]},
                "b": {"direction": "input", "bits": [3]},
                "y": {"direction": "output", "bits": [4]},
            },
            "cells": {"g": {"type": "$_AND_", "connections": {"A": [2], "B": [3], "Y": [4]}}},
        }
        BUILD.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BUILD, prefix="t_verify_") as tmp:
            path = Path(tmp) / "and.json"
            path.write_text(json.dumps({"modules": {"top": module}}), encoding="utf-8")
            net = Netlist(path, top="top")
        inputs, expected = {"a": [0, 0, 1, 1], "b": [0, 1, 0, 1]}, {"y": [0, 0, 0, 1]}
        self.assertEqual(_mismatches(net.run(inputs), expected), 0)
        self.assertEqual(_mismatches(_mutant(net).run(inputs), expected), 4)  # инверсия выхода видна на каждом векторе
        self.assertEqual(_mismatches(net.run(inputs), expected), 0)  # исходный нетлист не испорчен


if __name__ == "__main__":
    unittest.main()
