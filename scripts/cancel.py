#!/usr/bin/env python3
"""Отменил ли владелец команду на ходу: «…куда её положить, отмена, ничего не делай».

  CMD_TEXT="…" python3 scripts/cancel.py   # код 0 — отмена, 1 — нет

Диктовка без пунктуации, поэтому смотрим только на последние слова: «отмена» или «отбой» среди них —
это владелец прервал себя. Слово в начале или середине («добавь фильм Отмена в список») — не отмена.
"""
from __future__ import annotations

import os
import re
import sys

CANCEL_WORDS = {"отмена", "отбой", "отменяю"}
LAST_WORDS = 4


def is_cancelled(text: str) -> bool:
    words = re.findall(r"[а-яa-z]+", text.lower().replace("ё", "е"))
    return any(w in CANCEL_WORDS for w in words[-LAST_WORDS:])


if __name__ == "__main__":
    sys.exit(0 if is_cancelled(os.environ.get("CMD_TEXT", "")) else 1)
