"""Ассемблер Triada -> образ IMEM/DMEM для виртуальной платы (RTL).

Парсер и семантика — эталон Ф0 (reference/triada_f0/triada/isa.py): тот же Program,
что у Machine.run, поэтому метки, регистр команд и условия TST совпадают по определению.

Формат слова IMEM (32 бита): [31:28] код операции, [27:16] = 0, [15:0] операнд.
  LDA/STO/ADD — адрес ячейки DMEM (< 4096); JMP — индекс команды;
  ROT — k по модулю 2^16 (дополнительный код, ROT -1 = 31);
  TST — условие Z=0, N=1, L=2; FOLD/NFOLD — k в диапазоне 1..255.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "reference", "triada_f0"))
from triada.isa import Program  # noqa: E402

OPCODE = {"LDA": 1, "STO": 2, "ADD": 3, "NEG": 4, "ROT": 5, "TST": 6, "JMP": 7,
          "CTZ": 8, "FOLD": 9, "NFOLD": 10, "STP": 11}
COND = {"Z": 0, "N": 1, "L": 2}
DMEM_WORDS = 4096


class Image:
    def __init__(self, words, names, labels, source):
        self.words = words        # список 32-битных слов IMEM
        self.names = names        # имя ячейки -> адрес DMEM
        self.labels = labels      # метка -> индекс команды
        self.source = source

    def ans_addr(self):
        return self.names.get("ANS", 0xFFFF)


def assemble(source, data_names=()):
    prog = Program(source)
    names = {}

    def addr_of(name):
        if name not in names:
            if len(names) >= DMEM_WORDS:
                raise ValueError("DMEM переполнена: больше 4096 ячеек")
            names[name] = len(names)
        return names[name]

    for n in data_names:
        addr_of(n)
    words = []
    for ins in prog.code:
        op = ins.op
        if op in ("LDA", "STO", "ADD"):
            operand = addr_of(ins.arg)
        elif op == "JMP":
            operand = prog.labels[ins.arg]
        elif op == "ROT":
            operand = ins.arg & 0xFFFF
        elif op == "TST":
            operand = COND[ins.arg]
        elif op in ("FOLD", "NFOLD"):
            if not 1 <= ins.arg <= 255:
                raise ValueError(f"строка {ins.line}: {op} k вне 1..255 для платы")
            operand = ins.arg
        else:
            operand = 0
        words.append((OPCODE[op] << 28) | operand)
    return Image(words, names, dict(prog.labels), source)


if __name__ == "__main__":
    img = assemble(sys.stdin.read())
    for i, w in enumerate(img.words):
        print(f"{i:4d}  0x{w:08X}")
    print("names:", img.names)
