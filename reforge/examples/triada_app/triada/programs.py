"""Программы из исследования 2026-10-29 для эмулятора команд."""

from .ring import Ring

__all__ = ["KILBURN_RING", "FIGURE8_DIVISION", "kilburn_data", "figure8_data"]

# Алгоритм Килберна (1948), перенесённый на кольцевую машину: перебор b сверху
# вниз, пробное вычитание до ухода в минус, восстановление остатка, проверка нуля.
KILBURN_RING = """\
    LDA NB
    NEG
    STO B
OUTER:
    LDA N
SUBL:
    ADD NB          ; r <- r - b
    TST N           ; ушли в минус: пропуск
    JMP SUBL
    ADD B           ; восстановить остаток
    TST Z           ; ноль: делитель найден
    JMP NEXT
    LDA B
    STO ANS
    STP
NEXT:
    LDA NB          ; b <- b - 1 (храним -b, прибавляем 1)
    ADD ONE
    STO NB
    NEG
    STO B
    JMP OUTER
"""

# Машина-восьмёрка: чётное число делится поворотом, нечётное — делением
# столбиком на p = 3, 5, 7, ... пока частное не станет меньше p.
FIGURE8_DIVISION = """\
    LDA N
    TST L           ; нечётное: пропуск
    JMP EVEN
    JMP ODD
EVEN:
    ROT -1          ; деление на 2 = поворот
    STO ANS
    STP
ODD:
TRY:
    LDA ZERO
    STO Q
    LDA N
    STO R
    LDA P
    ROT 16
    NEG
    STO NPK         ; -p * 2^16
    LDA B16
    STO BIT
STEP:
    LDA R
    ADD NPK
    TST N
    JMP KEEP
    JMP SKIP
KEEP:
    STO R
    LDA Q
    ADD BIT
    STO Q
SKIP:
    LDA BIT
    ADD MONE
    TST Z
    JMP SHIFT
    JMP DONE
SHIFT:
    LDA BIT
    ROT -1
    STO BIT
    LDA NPK
    ROT -1          ; поворот работает и для отрицательных
    STO NPK
    JMP STEP
DONE:
    LDA R
    TST Z
    JMP NOTDIV
    LDA Q
    STO ANS
    STP
NOTDIV:
    LDA P
    NEG
    ADD Q
    TST N           ; частное меньше p: N простое
    JMP NEXTP
    LDA ONE
    STO ANS
    STP
NEXTP:
    LDA P
    ADD TWO
    STO P
    JMP TRY
"""


def kilburn_data(N: int, ring: Ring = None) -> dict:
    ring = ring or Ring(32)
    if not 2 <= N <= ring.sign_bit - 1:
        raise ValueError("N вне диапазона слова")
    return {"N": ring.encode(N), "NB": ring.encode(-(N - 1)), "ONE": 1, "ANS": 0}


def figure8_data(N: int, ring: Ring = None) -> dict:
    ring = ring or Ring(32)
    if not 2 <= N <= 1 << 18:
        raise ValueError("программа рассчитана на 2 <= N <= 2^18, как у Килберна")
    return {
        "N": ring.encode(N), "ONE": 1, "TWO": 2, "MONE": ring.encode(-1),
        "ZERO": 0, "P": 3, "B16": 1 << 16, "ANS": 0,
    }
