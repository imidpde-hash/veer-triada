# Локальный интерфейс ВЕЕР 1.1

Для старых опытов сохранена версия формата 1.0.0 и прежняя цепочка отпечатков. Режим extended или источник parity используют формат 1.1.0.

CLI и HTTP используют одну реализацию в [veer/lab.py](veer/lab.py). Вызовы независимы. Нет аккаунта, сетевого сервиса моделей или фонового сбора данных.

## Примеры из каталога релиза

```powershell
python -B veer_mini.py
python -B veer_mini.py --world 3 --quiet
python -B -m veer run --world 3 --seed 42 --output my-fork.json
python -B -m veer verify my-fork.json
python -B -m veer run --source logic --mode formula --tacts 1 --output my-logic.json
python -B -m veer run --source switch --change 16 --tacts 40
python -B -m veer run --source custom --rule 00011010001111000001001001000011 --fixed --tacts 10
python -B -m veer run --rows examples/rows.txt --holdout 8
python -B -m veer bench --output results
python -B -m veer run --mode extended --source parity --world 42 --tacts 1 --output my-parity.json
python -B -m veer.research --output results
python -B reproduce.py run my-run
python -B reproduce.py compare my-run
```

Без параметра --output на экран выводится краткая сводка. Полный JSON содержит все такты. Для команды verify код возврата 0 означает совпадение, 1 означает расхождение, 2 означает ошибку формата или файла. Команда bench заново формирует три CSV и сводку. Используйте отдельную папку для новых расчётов, чтобы не изменять проверенные файлы релиза.

## Методы

| Метод | Путь | Результат |
| --- | --- | --- |
| GET | /api/health | status и version |
| POST | /api/run | JSON настроек на входе, полный отчёт на выходе |
| POST | /api/verify | Полный отчёт на входе, логическое поле match на выходе |
| GET | /reports/summary.json | Сводка проверенной серии |
| GET | /reports/control.csv, /reports/control.json | 128 парных сравнений и итог |
| GET | /reports/devices.json, /reports/research.md | Повтор в четырёх средах и текст отчёта |
| GET | /reports/glossary.json, /reports/formulas.json | Словарь и программы с полными законами |
| GET | /reports/mini.csv, /reports/blind.csv, /reports/holdout.csv | Результаты отдельных запусков |

```powershell
$base = 'http://127.0.0.1:8765'
$config = @{mode='formula'; source='logic'; tacts=1; horizon=8; seed=42; world=7}
$run = Invoke-RestMethod "$base/api/run" -Method Post -ContentType 'application/json' -Body ($config | ConvertTo-Json)
$run | Select-Object program,seen,truthHits,rawHits,score,forks
Invoke-RestMethod "$base/api/verify" -Method Post -ContentType 'application/json' -Body ($run | ConvertTo-Json -Depth 20 -Compress)
```

Лимит тела запуска 64 КиБ, сверки 1 МиБ. Обязательно application/json. Некорректные данные дают 400, другой хост или источник 403, слишком большое тело 413, другой формат 415, перегрузка 429. Только localhost и 127.0.0.1. Запросы со сторонних сайтов не поддерживаются.

## Поля настройки

| Поле | По умолчанию | Значение |
| --- | --- | --- |
| mode | table | table, formula или extended |
| source | demo | demo, logic, parity, custom, switch или rows |
| seed | 42 | Целое от 0 до 4 294 967 295 для роя |
| world | 7 | То же ограничение. Для demo и switch выбирает мир, для logic, parity и custom задаёт начальную строку |
| tacts | 64 | От 1 до 128 |
| horizon | 8 | От 1 до 16 строк |
| early | true | Разрешить остановку при созревании. CLI-флаг --fixed отключает её |
| rule | обязательно в custom | Ровно 32 знака 0 или 1, старший бит первым |
| change | 16 в switch | После какого такта инвертировать закон. Строго меньше tacts |
| rows | обязательно в rows | Массив из 2–129 строк по 64 бита, первая клетка слева |
| holdout | 0 в rows | От 0 до 16 строк в конце, оставляя минимум две обучающие строки |

Для switch и rows досрочная остановка выключена. В режиме rows число переходов равно числу строк минус 1 минус holdout. При holdout больше нуля горизонт равен holdout. При holdout=0 горизонт настраивается, сверка недоступна. Настройки нормализуются перед экспортом. Параметры другого источника и лишние поля отвергаются.

## Что читать в JSON

- frames содержит после каждого такта строку row, прогноз до неё prediction, ошибки errors, ошибки отобранного мира topErrors, маски mask и lock, последние ответы values, голоса за единицу votes, счётчики counts, серии streak, номера изменённых changed, снятых thawed и новых locked фиксаций. Индекс 0 соответствует входу 00000.
- law и raw содержат строку из 32 битов с учётом обязательных поправок и до них соответственно. program содержит читаемую формулу. truth доступна только при симуляции.
- seenHits относится к показанным входам с их последними запомненными ответами. truthHits и rawHits относятся к действующему полному закону среды, включая неувиденные входы.
- forks содержит тройки из номера невидимого входа, числа голосов за единицу и за ноль.
- future содержит prediction, votes, unknown и actual. Элемент unknown отмечает зависимость от непроверенных переходов вдоль пути лидера.
- score.hits и score.total считают верные и проверенные клетки. score.fan считает разногласия. score.unsupported считает клетки с зависимостью от догадок. При отсутствии проверки hits и actual равны null.
- chain фиксирует динамику ученика. digest фиксирует весь отчёт. Для сравнения опытов с разными настройками, но одинаковыми обучающими строками, сравнивайте chain.

[Пример с развилкой](examples/fork.json) · [Программа на одном такте](examples/one.json) · [Созревшая формула](examples/logic.json)
