#!/usr/bin/env python3
"""Сводка расхода токенов по usage/*.csv.

  python3 scripts/usage.py            — все месяцы
  python3 scripts/usage.py 2026-12    — один месяц
"""
from __future__ import annotations

import csv
import sys
from collections import defaultdict
from pathlib import Path

import os

# Читать usage/ из репозитория данных (по умолчанию — текущая папка).
ROOT = Path(os.environ.get("DATA_DIR") or Path.cwd()) / "99 🔧 Служебное"
NUM = ("input_tokens", "cache_write_tokens", "cache_read_tokens", "output_tokens", "total_tokens", "cost_usd",
       "duration_s")


def k(n: float) -> str:
    return f"{n / 1000:,.0f}k".replace(",", " ") if n >= 1000 else f"{n:.0f}"


def load(month: str | None) -> list[dict]:
    rows = []
    for f in sorted((ROOT / "usage").glob("*.csv")):
        if month and f.stem != month:
            continue
        for r in csv.DictReader(f.open(encoding="utf-8")):
            if r.get("datetime") == "datetime":  # заголовок, задвоенный при слиянии
                continue
            for n in NUM:
                try:
                    r[n] = float(r.get(n) or 0)
                except ValueError:
                    r[n] = 0.0
            rows.append(r)
    return rows


def table(title: str, groups: dict[str, list[dict]]) -> None:
    print(f"\n{title}")
    print(f"{'':28} {'запусков':>8} {'токенов':>9} {'на запуск':>10} {'вывод':>7} {'$ API':>7}")
    for name, rs in sorted(groups.items(), key=lambda x: -sum(r["total_tokens"] for r in x[1])):
        tot = sum(r["total_tokens"] for r in rs)
        print(f"{name[:28]:28} {len(rs):>8} {k(tot):>9} {k(tot / len(rs)):>10} "
              f"{k(sum(r['output_tokens'] for r in rs)):>7} {sum(r['cost_usd'] for r in rs):>7.2f}")


def main() -> None:
    month = sys.argv[1] if len(sys.argv) > 1 else None
    rows = load(month)
    if not rows:
        sys.exit("Нет данных в usage/")
    tot = {n: sum(r[n] for r in rows) for n in NUM}
    print(f"Запусков: {len(rows)}, ошибок: {sum(r['status'] != 'ok' for r in rows)}")
    print(f"Токенов: {k(tot['total_tokens'])} — чтение кэша {k(tot['cache_read_tokens'])}, "
          f"запись в кэш {k(tot['cache_write_tokens'])}, ввод {k(tot['input_tokens'])}, вывод {k(tot['output_tokens'])}")
    print(f"Эквивалент цены API: ${tot['cost_usd']:.2f} (по подписке не списывается, расходует её лимиты)")
    table("По месяцам", _group(rows, lambda r: r["datetime"][:7]))
    table("По скиллам", _group(rows, lambda r: r["skills"] or "(без скилла)"))
    print("\nСамые дорогие запуски:")
    for r in sorted(rows, key=lambda r: -r["total_tokens"])[:5]:
        print(f"  {r['datetime']}  {k(r['total_tokens']):>6}  {r['skills'] or '—':16} {r['command'][:60]}")


def _group(rows, key):
    g = defaultdict(list)
    for r in rows:
        g[key(r)].append(r)
    return g


if __name__ == "__main__":
    main()
