"""Зеркало алгоритмов RTL на Python: те же ширины шин и число стадий, что в rtl/src/*.sv.

Зачем: пока симулятор не установлен, проверяем сам алгоритм RTL (разбиение на куски,
число стадий свёртки, смещение NFOLD, достаточность ширины) против эталона Ф0.
Это проверка алгоритма, а не SystemVerilog-кода: код проверит Verilator на векторах.
"""

__all__ = ["STAGES", "fold_rtl", "nfold_rtl"]

STAGES = 8  # совпадает с параметром STAGES в rtl/src/ring_fold.sv


def _chunks(w: int, k: int) -> int:
    return -(-w // k)


def _clog2(v: int) -> int:
    return (v - 1).bit_length()


def fold_rtl(x: int, w: int, k: int, stages: int = STAGES) -> int:
    """x mod (2^k − 1) так, как считает rtl/src/ring_fold.sv."""
    ch = _chunks(w, k)
    sw = k + _clog2(ch + 1) + 1
    m = (1 << k) - 1
    lim = 1 << sw
    s = 0
    for i in range(ch):
        s += (x >> (i * k)) & m
    assert s < lim, "суммирование кусков не помещается в SW"
    for _ in range(stages):
        s = (s & m) + (s >> k)
        assert s < lim, "стадия свёртки не помещается в SW"
    assert s <= m, f"STAGES={stages} мало для W={w}, K={k}"
    return 0 if s == m else s


def nfold_rtl(x: int, w: int, k: int) -> int:
    """x mod (2^k + 1) так, как считает rtl/src/ring_nfold.sv."""
    ch = _chunks(w, k)
    dw = k + _clog2(ch + 1) + 2
    m = (1 << k) - 1
    mod = (1 << k) + 1
    bias = ch * mod
    pos = neg = 0
    for i in range(ch):
        piece = (x >> (i * k)) & m
        if i % 2 == 0:
            pos += piece
        else:
            neg += piece
    d = pos + bias - neg
    assert 0 <= d < (1 << dw), "разность не помещается в DW"
    return d % mod
