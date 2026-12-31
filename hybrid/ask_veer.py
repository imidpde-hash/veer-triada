"""LM Studio tool caller. The local model cannot select a host, command, path or URL."""

import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

from cluster import control, worker

MODEL = "qwen/qwen3-4b-2507"
ENDPOINT = "http://127.0.0.1:1234/v1/chat/completions"
TOOL = {
    "type": "function",
    "function": {
        "name": "veer_check",
        "description": "Compute the preselected VEER + Triada experiment and return verified numerical results.",
        "parameters": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
}
QUESTIONS = [
    ("Какое значение использовано после повтора?", "used"),
    ("Что декодировали до повтора?", "decoded_first"),
    ("Какой модуль у канала с ошибочным остатком?", "affected_channel_modulus"),
    ("Сколько состояний сверено на каждом компьютере?", "states_per_node"),
    ("Сколько миров в рое?", "worlds"),
    ("Сколько оценок проверено?", "checked_scores"),
    ("Сколько битов прогноза совпало?", "future_matches"),
    ("Сколько входных сочетаний увидел рой?", "known_inputs"),
    ("Сколько слов остатков взято из записи?", "recorded_words"),
    ("Сколько оценок восстановлено из состояний?", "reconstructed_scores"),
]


LABELS = {
    "scenario": "Опыт",
    "matched_nodes": "Компьютеров с совпавшим результатом",
    "nodes": "Участники",
    "states_per_node": "Сверенных состояний на каждом компьютере",
    "worlds": "Миров в рое",
    "sum_expected": "Верная сумма по операндам",
    "decoded_first": "Декодированное значение до повтора",
    "used": "Итоговое значение, использованное после повтора",
    "affected_channel_modulus": "Модуль канала с ошибочным остатком",
    "correct_residue": "Правильный остаток",
    "recorded_residue": "Записанный остаток с ошибкой",
    "checked_scores": "Всего проверено оценок",
    "recorded_words": "Слов остатков взято из записи",
    "reconstructed_scores": "Оценок восстановлено из состояний",
    "future_matches": "Совпавших битов прогноза",
    "future_total": "Длина прогноза в битах",
    "known_inputs": "Входных сочетаний, которые увидел рой",
    "crystallized": "Закреплённых битов закона",
    "unobserved": "Неизвестных входов",
    "rule": "Таблица закона",
    "formula": "Формула",
    "learner": "Реализация ВЕЕРа",
    "checker": "Дополнительная проверка",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def message(history, tools=False):
    body = {
        "model": MODEL,
        "messages": history,
        "temperature": 0,
        "max_tokens": 160,
        "ttl": 450,
    }
    if tools:
        body["tools"] = [TOOL]
    req = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with op.open(req, timeout=100) as response:
        result = json.load(response)
    if result["model"] != MODEL:
        raise RuntimeError("Unexpected local model identity")
    return result["choices"][0]["message"]


def ask(question, invoke, numeric=False):
    if not 1 <= len(question) <= 1500:
        raise ValueError("Question length must be 1..1500")
    instructions = "Call veer_check once before answering. Use the resulting facts only. Reply in Russian. Do not invent data. A corrupted residue means an ошибочный остаток in one channel. The modulus itself is unchanged."
    if numeric:
        instructions += (
            " Your final reply must consist of one decimal integer without punctuation."
        )
    history = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": question},
    ]
    call = message(history, True)
    calls = call.get("tool_calls") or []
    if (
        len(calls) != 1
        or calls[0]["function"]["name"] != "veer_check"
        or json.loads(calls[0]["function"]["arguments"]) != {}
    ):
        raise RuntimeError(
            "Model did not request the one permitted tool. No unverified answer returned."
        )
    data = invoke()
    history.extend(
        [
            {
                "role": "assistant",
                "content": call.get("content") or "",
                "tool_calls": calls,
            },
            {
                "role": "tool",
                "tool_call_id": calls[0]["id"],
                "content": json.dumps(
                    {LABELS.get(k, k): v for k, v in data.items()},
                    ensure_ascii=False,
                    indent=2,
                ),
            },
        ]
    )
    reply = message(history)
    if reply.get("tool_calls") or not reply.get("content"):
        raise RuntimeError("Empty final model reply")
    return {
        "model": MODEL,
        "tool": "veer_check",
        "answer": reply["content"].strip(),
        "facts": data,
    }


def test(cluster):
    cached = None

    def invoke():
        nonlocal cached
        if cached is None:
            cached = control(cluster)
        return cached

    rows = []
    for q, key in QUESTIONS:
        start = time.perf_counter()
        try:
            item = ask(q, invoke, True)
            answer = item["answer"]
            expected = item["facts"][key]
            row = {
                "field": key,
                "tool_called": True,
                "correct": answer == str(expected),
                "expected": expected,
                "output": answer if answer.isdecimal() else "non-numeric",
            }
        except RuntimeError as err:
            row = {
                "field": key,
                "tool_called": False,
                "correct": False,
                "error": str(err),
            }
        row["seconds"] = round(time.perf_counter() - start, 3)
        rows.append(row)
    return {
        "model": MODEL,
        "correct": sum(x["correct"] for x in rows),
        "count": len(rows),
        "shared_verified_replay": cached,
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cluster",
        action="store_true",
        help="Cross-check the synthetic example on both existing peers",
    )
    parser.add_argument("--test", action="store_true")
    parser.add_argument(
        "--job",
        type=Path,
        help="Local JSON job. Only selected facts are sent to the loopback model.",
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "question",
        nargs="?",
        default="Какую ошибку обнаружил ВЕЕР, какая сумма использована и сколько ПК дали одинаковый результат?",
    )
    p = parser.parse_args()
    if p.job and (p.cluster or p.test):
        parser.error(
            "Custom records stay local. Use --cluster and --test for the fixed demo only."
        )

    def invoke():
        if not p.job:
            return control(p.cluster)
        obj = worker(json.loads(p.job.read_bytes()))
        data = {
            "scenario": "Локальный повтор загруженной записи",
            "checked_scores": obj["checks"],
            "recorded_words": obj["recorded_words"],
            "reconstructed_scores": obj["reconstructed_scores"],
            "formula": obj["model"]["formula"],
            "known_inputs": obj["model"]["known_mask"].bit_count(),
            "unobserved": len(obj["model"]["forks"]),
            "learner": obj["route"]["veer"],
            "checker": obj["route"]["triada"],
            "matched_nodes": 1,
        }
        if obj["event"]:
            e = obj["event"]
            data.update(
                {
                    "sum_expected": e["audit"]["expected"],
                    "decoded_first": e["audit"]["decoded"],
                    "Записано как итог в исходном журнале": obj["recorded_audit"][
                        "used"
                    ],
                    "Был повтор": not e["accepted"],
                    "Принято гибридом после проверки": e["used"],
                    "used": e["used"],
                }
            )
        return data

    report = test(p.cluster) if p.test else ask(p.question, invoke)
    if p.json or p.test or p.job:
        print(json.dumps(report, indent=2, ensure_ascii=True))
    else:
        f = report["facts"]
        print("Проверенные числа")
        print(
            f"VEER / {f['learner']} + {f['checker']} | {f['matched_nodes']} PC | {f['decoded_first']} -> {f['used']} | {f['future_matches']} / {f['future_total']}"
        )
        print("Пояснение локальной модели")
        print(report["answer"])
    return int(p.test and report["correct"] != report["count"])


if __name__ == "__main__":
    sys.exit(main())
