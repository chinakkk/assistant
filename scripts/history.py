#!/usr/bin/env python3
"""История записей: после каждой команды — строка с номером в «0 🕘 История/История.md» (новые сверху):
что сказал владелец и какие заметки созданы, изменены, перемещены. Пишет workflow, не агент — поэтому точно.

Запускать из корня репозитория данных после работы агента, до коммита. Окружение: CMD_TEXT.
Печатает номер записи (или ничего, если заметки не менялись). Переносы заметок (git видит как rename)
исправляют ссылки в прежних записях истории.
"""
from __future__ import annotations

import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

HISTORY = Path("0 🕘 История") / "История.md"
SKIP = ("99 🔧 Служебное/", "98 ⚙️ Настройки/", "0 🕘 История/", ".")
ICON = {"A": "🆕", "M": "✏️", "R": "➡️", "D": "🗑"}
HEADER = """# История

Что и куда записал ассистент — новые сверху. Номер можно назвать голосом: «перемести 13 в Работу»,
«где заметка 13», «что ты записал последним». Файл ведёт ассистент сам.

"""


def git(*args: str) -> str:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], capture_output=True, text=True, check=True).stdout


def link(path: str) -> str:
    p = path[:-3] if path.endswith(".md") else path
    return f"[[{p}|{Path(p).name}]]"


def main() -> None:
    git("add", "-A")
    changes = []
    for line in git("diff", "--cached", "--name-status", "-M").splitlines():
        parts = line.split("\t")
        status, paths = parts[0][0], parts[1:]
        path = paths[-1]
        if not path.endswith(".md") or path.startswith(SKIP):
            continue
        changes.append((status, paths))
    if not changes:
        return

    text = HISTORY.read_text(encoding="utf-8") if HISTORY.exists() else HEADER
    nums = [int(n) for n in re.findall(r"\*\*№(\d+)\*\*", text)]
    num = max(nums, default=0) + 1

    items = []
    for status, paths in changes:
        if status == "R":
            old, new = (p[:-3] for p in paths)
            # Прежние записи ведут на новое место.
            text = text.replace(f"[[{old}|", f"[[{new}|").replace(f"[[{old}]]", f"[[{new}]]")
            items.append(f"{link(paths[1])} {ICON['R']} из `{Path(old).parent}`")
        elif status == "D":
            items.append(f"~~{Path(paths[0][:-3]).name}~~ {ICON['D']}")
        else:
            items.append(f"{link(paths[0])} {ICON.get(status, '✏️')}")

    cmd = " ".join(os.environ.get("CMD_TEXT", "").split())
    cmd = (cmd[:120] + "…") if len(cmd) > 120 else cmd
    entry = f"- **№{num}** · {datetime.now():%d.%m %H:%M} · «{cmd}» → " + ", ".join(items) + "\n"

    i = text.find("- **№")
    text = text[:i] + entry + text[i:] if i >= 0 else text.rstrip("\n") + "\n\n" + entry
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    HISTORY.write_text(text, encoding="utf-8")
    git("add", str(HISTORY))
    print(num)


if __name__ == "__main__":
    main()
