#!/usr/bin/env python3
"""Вложения к команде: фото и файлы, которые Быстрая команда iPhone загрузила в чат владельца с ботом
(sendDocument), а в команду передала их file_id (`client_payload.files`, через пробел или с новой строки).

  FILES="id1 id2" TELEGRAM_BOT_TOKEN=… python3 scripts/attachments.py   # из корня репозитория данных

Скачивает их в `.inbox/1.jpg`, `.inbox/2.pdf`… и печатает список для промпта агента (что скачано, что нет).
`.inbox/` не коммитится (commit_data.sh удаляет его перед коммитом): в заметки попадает только то,
что агент сам перенёс туда по просьбе владельца.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

INBOX = Path(".inbox")
MAX_FILES = 10
MAX_BYTES = 20 * 1024 * 1024  # больше Bot API скачивать не даёт
KINDS = {"jpg": "фото", "jpeg": "фото", "png": "картинка", "heic": "фото", "webp": "картинка",
         "mov": "видео", "mp4": "видео", "m4v": "видео", "pdf": "PDF"}


def api(token: str, method: str, **params) -> dict:
    url = f"https://api.telegram.org/bot{token}/{method}?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:  # Bot API отвечает JSON и при ошибке
        try:
            return json.load(e)
        except Exception:  # noqa: BLE001
            return {"ok": False, "description": f"HTTP {e.code}"}


def size_label(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} МБ" if n >= 1024 * 1024 else f"{max(1, n // 1024)} КБ"


def main() -> None:
    ids = [x for x in re.split(r"[\s,]+", os.environ.get("FILES", "")) if x][:MAX_FILES]
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not ids:
        return
    if not token:
        print("- ⚠️ Вложения не скачаны: нет секрета TELEGRAM_BOT_TOKEN")
        return
    INBOX.mkdir(exist_ok=True)
    for i, fid in enumerate(ids, 1):
        info = api(token, "getFile", file_id=fid)
        if not info.get("ok"):
            why = info.get("description", "ошибка")
            if "too big" in why:
                why = "файл больше 20 МБ — бот такие скачать не может"
            print(f"- ⚠️ Вложение {i} не скачано: {why}")
            continue
        path = info["result"].get("file_path", "")
        ext = (Path(path).suffix.lstrip(".") or "bin").lower()
        dest = INBOX / f"{i}.{ext}"
        url = f"https://api.telegram.org/file/bot{token}/{urllib.parse.quote(path)}"
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
                f.write(r.read(MAX_BYTES + 1))
        except Exception as e:  # noqa: BLE001
            print(f"- ⚠️ Вложение {i} не скачано: {type(e).__name__}")
            continue
        print(f"- `{dest}` — {KINDS.get(ext, 'файл')}, {size_label(dest.stat().st_size)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 — без вложений команда всё равно выполняется
        print(f"- ⚠️ Вложения не скачаны: {type(e).__name__}")
        sys.exit(0)
