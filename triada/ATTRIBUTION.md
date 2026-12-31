# ATTRIBUTION

## Сторонние библиотеки, модели, данные, шрифты
Модель Ф0 (`app/triada`) использует только стандартную библиотеку Python (проверено на Python 3.15.1).

Ф1 (`app/triada_rtl`) использует инструменты из окружения `.venv`. Их код в проект не копируется; точные версии и SHA-256 — в `app/requirements.lock.txt`.

| Пакет | Версия | Лицензия (по PyPI) | Источник |
|---|---|---|---|
| amaranth | 0.5.10 | BSD-2-Clause | https://github.com/amaranth-lang/amaranth |
| yowasp-yosys (Yosys) | 0.70.0.0.post1259 | ISC | https://github.com/YoWASP/yosys |
| yowasp-runtime | 1.96 | ISC | https://github.com/YoWASP/runtime-py |
| wasmtime | 47.0.1 | Apache-2.0 WITH LLVM-exception | https://pypi.org/project/wasmtime/ |
| jinja2 | 3.1.6 | BSD (по PyPI поле не заполнено) | https://github.com/pallets/jinja/ |
| markupsafe | 3.0.4 | BSD-3-Clause | https://github.com/pallets/markupsafe/ |
| click | 8.5.0 | BSD-3-Clause | https://github.com/pallets/click/ |
| jschon | 0.11.1 | MIT | https://github.com/marksparkza/jschon |
| rfc3986 | 2.0.0 | Apache 2.0 | https://pypi.org/project/rfc3986/ |
| pyvcd | 0.4.2 | MIT | https://pypi.org/project/pyvcd/ |
| platformdirs | 4.13.0 | MIT | https://pypi.org/project/platformdirs/ |

Файлы `artifacts/rtl/*.v` сгенерированы Yosys из схемы проекта.
Формальная проверка нетлистов iCE40 использует модели ячеек `+/ice40/cells_sim.v` из поставки Yosys (ISC); в проект они не копируются.
Симулятор нетлистов `app/triada_rtl/gatesim.py` написан в проекте; смысл ячеек взят из описаний Yosys (`simcells.v`, `cells_sim.v`).

## Идеи и источники вдохновения
Код не копировался. Библиографические данные приведены по памяти: не проверено.

- Manchester Baby (SSEM, 1948; Williams, Kilburn, Tootill): программа Килберна поиска наибольшего делителя 2^18, трубка Уильямса — Килберна.
- Исходная заметка Имре от 2026-10-29. Её SHA-256 указан в `evidence/timestamps/HASHES.sha256`, сама заметка не публикуется.
- Система остаточных классов с модулями {2^n − 1, 2^n, 2^n + 1}: классический набор из литературы по RNS.
- Избыточная RNS для обнаружения ошибок: Barsi, Maestrini (1973).
- Тест Миллера — Рабина (Miller 1976, Rabin 1980); основания 2, 7, 61 для N < 4 759 123 141 (Jaeschke 1993).
- ρ-метод Полларда (1975) в варианте Брента (1980).
- Деление без восстановления остатка: классическая схема.
