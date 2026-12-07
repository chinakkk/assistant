#!/usr/bin/env python3
"""Кодирует ссылки на заметки в ответе агента: пробелы и эмодзи → %XX (кириллица остаётся читаемой).

Агент пишет путь как есть (`.../blob/main/1 📥 Входящие/Идея.md`), а Telegram обрывает ссылку на пробеле/эмодзи.
Ссылка тянется до `.md` в той же строке.  Использование: fix_links.py reply.txt (правит на месте).
"""
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote, unquote

REPO = os.environ.get("DATA_REPO") or os.environ.get("GITHUB_REPOSITORY") or "OWNER/DATA"
PREFIX = f"https://github.com/{REPO}/blob/main/"
LINK = re.compile(re.escape(PREFIX) + r"(.+?\.md)")


def keep(ch: str) -> bool:
    # Латиница/цифры/безопасные знаки и кириллица — как есть; остальное (пробел, эмодзи, VS16) — кодировать.
    return (ch.isascii() and (ch.isalnum() or ch in "/-_.~()%")) or "Ѐ" <= ch <= "ӿ"


def encode(path: str) -> str:
    return "".join(ch if keep(ch) else quote(ch, safe="") for ch in unquote(path))


def fix(text: str) -> str:
    return LINK.sub(lambda m: PREFIX + encode(m.group(1)), text)


if __name__ == "__main__":
    p = Path(sys.argv[1])
    if p.exists():
        p.write_text(fix(p.read_text(encoding="utf-8")), encoding="utf-8")
