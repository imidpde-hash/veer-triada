"""Демо-приложение «Триады»: наибольший собственный делитель N за один прогон.

Конвейер тот же, что проверяет verify.py: CTZ (чётность) -> FOLD-сито ->
Миллер — Рабин -> Поллард — Брент, затем центр сверки по двоичному пути и
каналам RNS. Ответ — наибольший собственный делитель N, то есть N // spf,
где spf — наименьший простой делитель. Для полупростого N = p·q (p < q)
это совпадает с наибольшим простым делителем q.

Запуск из папки app:  python -m triada.demo 1234567
Ф0: только стандартная библиотека, без сети.
"""

import sys
import time
from dataclasses import dataclass

from .lpd import Engine

__all__ = ["FactorResult", "factor", "factor_timed", "main"]

# Зерно как в verify.py: ответ от него не зависит, счётчики — воспроизводимы.
SEED = 20261029

_ENGINE = None


def _engine() -> Engine:
    """Один конвейер на процесс: план FOLD-сита строится один раз."""
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine(seed=SEED)
    return _ENGINE


@dataclass(frozen=True)
class FactorResult:
    """Полный результат одного прогона: ответ, путь, сверка и время конвейера."""

    n: int
    answer: int
    spf: int
    path: str
    seconds: float
    verified: bool


def factor(N: int) -> int:
    """Наибольший собственный делитель N (= N // spf), как делает verify.py.

    Проходит ring (кольцевая арифметика), rns (каналы вычетов), sieve
    (FOLD-сито) и lpd (конвейер с центром сверки). Домен Ф0: 2 <= N < 2^32.
    """
    return _engine().largest_proper_divisor(N).answer


def factor_timed(N: int) -> FactorResult:
    """factor(N) вместе с замером времени одного прогона конвейера."""
    engine = _engine()
    started = time.perf_counter()
    result = engine.largest_proper_divisor(N)
    seconds = time.perf_counter() - started
    return FactorResult(N, result.answer, result.spf, result.path, seconds, result.verified)


def _num(x: int) -> str:
    return f"{x:,}".replace(",", " ")


def _dur(seconds: float) -> str:
    for unit, scale in (("с", 1.0), ("мс", 1e-3), ("мкс", 1e-6), ("нс", 1e-9)):
        if seconds >= scale:
            return f"{seconds / scale:,.2f}".replace(",", " ").replace(".", ",") + f" {unit}"
    return f"{seconds / 1e-12:,.2f}".replace(",", " ").replace(".", ",") + " пс"


def _print_result(result: FactorResult) -> None:
    print(f"N                              = {_num(result.n)}")
    print(f"Наибольший собственный делитель = {_num(result.answer)}")
    print(f"Наименьший простой делитель    = {_num(result.spf)}")
    print(f"Путь конвейера                 = {result.path}")
    print(f"Сверка в центре                = {'пройдена' if result.verified else 'НЕ ПРОЙДЕНА'}")
    print(f"Проверка                       = {_num(result.answer)} × {_num(result.spf)} = {_num(result.n)}")
    print(f"Время конвейера                = {_dur(result.seconds)}")


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("Использование: python -m triada.demo N", file=sys.stderr)
        print("Пример:        python -m triada.demo 1234567", file=sys.stderr)
        return 2
    raw = args[0].replace("_", "").replace(" ", "")
    try:
        n = int(raw)
    except ValueError:
        print(f"Не число: {args[0]!r}", file=sys.stderr)
        return 2
    try:
        result = factor_timed(n)
    except ValueError as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1
    _print_result(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
