#!/usr/bin/env python3
"""Последние команды владельца и ответы на них — в промпт агента, чтобы понимать продолжения
(«нет, перенеси на 6», «и туда же добавь …»). Источник — журнал `99 🔧 Служебное/log/YYYY-MM.md`.

  python3 scripts/recent.py [N]   # печатает до N (по умолчанию 5) последних строк журнала, старые сверху

Запускать из корня репозитория данных (или с DATA_DIR). Нет журнала — ничего не печатает.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

LOG_DIR = Path(os.environ.get("DATA_DIR") or ".") / "99 🔧 Служебное" / "log"
MAX_CELL = 300


def rows(path: Path) -> list[str]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        # Строки таблицы: «| дата | команда | результат |»; шапку и разделитель пропускаем.
        if line.startswith("| 20") and line.endswith("|"):
            out.append(line)
    return out


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    if not LOG_DIR.is_dir():
        return
    found: list[str] = []
    for f in sorted(LOG_DIR.glob("*.md"), reverse=True)[:2]:  # этот и прошлый месяц
        found = rows(f) + found
        if len(found) >= n:
            break
    for line in found[-n:]:
        cells = [c.strip() for c in line.strip("|").split(" | ")]
        if len(cells) < 3:
            continue
        date, cmd, result = cells[0], " | ".join(cells[1:-1]), cells[-1]
        print(f"- {date} · «{cmd[:MAX_CELL]}» → {result[:MAX_CELL]}")


if __name__ == "__main__":
    main()
