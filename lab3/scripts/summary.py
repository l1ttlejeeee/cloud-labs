"""Зводить результати compare.sh у Markdown-таблиці (results/summary.md)."""
import json
import pathlib
import re
import sys

out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "results")
load = lambda n: json.loads((out / n).read_text()) if (out / n).exists() else None
text = lambda n: (out / n).read_text().strip() if (out / n).exists() else "—"

runs = {k: load(f"{k}.json") for k in ("monolith", "microservices", "microservices-rebalanced", "microservices-tasks-x2")}
names = {"list": "Список задач", "get": "Одна задача", "create": "Створення задачі",
         "stats": "Статистика (агрегація)", "login": "Вхід (scrypt)", "mixed": "Змішане 70/20/10"}

lines = ["# Порівняння: моноліт vs мікросервіси", ""]
m = runs["monolith"]
if m:
    lines += [f"Навантаження k6: {m['vus']} віртуальних користувачів, {m['duration_s']} с на сценарій.", "",
              "| Сценарій | Моноліт, RPS | Мікросервіси, RPS | Δ RPS | Моноліт p50 / p95, мс | Мікросервіси p50 / p95, мс | Мікро, перерозподіл, RPS | Мікро, tasks ×2, RPS |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for key, title in names.items():
        a = runs["monolith"]["scenarios"].get(key)
        b = (runs["microservices"] or {}).get("scenarios", {}).get(key)
        r = (runs["microservices-rebalanced"] or {}).get("scenarios", {}).get(key)
        c = (runs["microservices-tasks-x2"] or {}).get("scenarios", {}).get(key)
        if not a or not b:
            continue
        delta = (b["rps"] - a["rps"]) / a["rps"] * 100 if a["rps"] else 0
        lines.append(f"| {title} | {a['rps']} | {b['rps']} | {delta:+.0f}% | {a['p50_ms']} / {a['p95_ms']} | "
                     f"{b['p50_ms']} / {b['p95_ms']} | {r['rps'] if r else '—'} | {c['rps'] if c else '—'} |")
code = load("code.json")
if code:
    mo, mi = code["monolith"], code["microservices"]
    lines += ["", "| Показник | Моноліт | Мікросервіси |", "|---|---:|---:|",
              f"| Python-файлів / рядків коду (без тестів) | {mo['code']['files']} / {mo['code']['lines']} | {mi['code']['files']} / {mi['code']['lines']} |",
              f"| Рядків конфігурації розгортання | {mo['deploy_lines']} | {mi['deploy_lines'] + mi['gateway_lines']} |",
              f"| Образів / контейнерів | {mo['images']} / {mo['containers']} | {mi['images']} / {mi['containers']} |"]
for title, name in (("Збирання", "build.txt"), ("Образи", "images.txt"), ("Запуск (моноліт)", "startup-monolith.txt"),
                    ("Запуск (мікросервіси)", "startup-micro.txt"), ("Пам'ять у спокої (моноліт)", "stats-idle-monolith.txt"),
                    ("Пам'ять у спокої (мікросервіси)", "stats-idle-micro.txt"), ("Під навантаженням (моноліт)", "stats-load-monolith.txt"),
                    ("Під навантаженням (мікросервіси)", "stats-load-micro.txt"), ("Перезапуски після навантаження (моноліт)", "restarts-monolith.txt"), ("Перезапуски після навантаження (мікросервіси)", "restarts-micro.txt"),
                    ("Відмова (моноліт)", "failure-monolith.txt"),
                    ("Відмова (мікросервіси)", "failure-micro.txt"), ("Ізоляція даних", "isolation-micro.txt"),
                    ("Перерозподіл CPU", "rebalance-cpus.txt"), ("Балансування tasks ×2", "scale-balance.txt"), ("Ресурси tasks ×2", "stats-scaled-micro.txt")):
    lines += ["", f"**{title}**", "", "```", text(name), "```"]
print("\n".join(lines))
