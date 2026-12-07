#!/usr/bin/env python3
"""Генерирует каталог дополнений addons/README.md из addons/*/addon.json.

Использование: python3 scripts/catalog.py          — перезаписать addons/README.md
               python3 scripts/catalog.py --check  — проверить, что каталог актуален (для CI и AGENTS.md)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "addons" / "README.md"
REQUIRED = ("title", "description", "intents")


def load() -> list[dict]:
    items = []
    for f in sorted((ROOT / "addons").glob("*/addon.json")):
        a = json.loads(f.read_text(encoding="utf-8"))
        missing = [k for k in REQUIRED if not a.get(k)]
        if missing:
            sys.exit(f"{f}: нет полей {', '.join(missing)}")
        if not (f.parent / "skill.md").exists():
            sys.exit(f"{f.parent}: нет skill.md")
        a["id"] = f.parent.name
        items.append(a)
    return sorted(items, key=lambda a: (a.get("order", 1000), a["id"]))


def render(items: list[dict]) -> str:
    lines = [
        "# Каталог возможностей",
        "",
        "Дополнения — возможности ассистента, которые каждый включает у себя: файл `98 ⚙️ Настройки/Дополнения.md`",
        "в своём репозитории данных, чеклист `- [x] <Название>`. Без файла включены все дополнения «по умолчанию».",
        "Свои уточнения к дополнению — `98 ⚙️ Настройки/Сценарии/<Название>.md`.",
        "",
        "Файл генерируется `scripts/catalog.py` из `addons/*/addon.json` — руками не править.",
        "",
        "| Дополнение | Что умеет | Пример команды | Что подключить | По умолчанию |",
        "|---|---|---|---|---|",
    ]
    for a in items:
        ex = a["intents"][0].get("examples", "")
        need = a.get("setup", "")
        if a.get("secrets"):
            need = (need + " " if need else "") + "Секреты: " + ", ".join(f"`{k}`" for k in a["secrets"])
        lines.append(
            f"| **{a['title']}** (`{a['id']}`) | {a['description']} | {ex} | {need or '—'} | "
            f"{'да' if a.get('default', True) else 'нет'} |"
        )
    lines += ["", "## Ключи", ""]
    for a in items:
        for k, how in (a.get("secrets") or {}).items():
            lines.append(f"- `{k}` ({a['title']}) — {how}")
    lines += ["", "Как добавить своё дополнение — см. `AGENTS.md` в корне репозитория.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    text = render(load())
    if "--check" in sys.argv:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != text:
            sys.exit("addons/README.md устарел: запусти python3 scripts/catalog.py")
        print("Каталог актуален")
    else:
        OUT.write_text(text, encoding="utf-8")
        print(f"{OUT.relative_to(ROOT)}: {len(load())} дополнений")
