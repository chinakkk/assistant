#!/usr/bin/env python3
"""Слежение за курсами — без нейросети (запускается по расписанию, .github/workflows/watch.yml).

Наблюдения — `99 🔧 Служебное/watch.json` в репозитории данных (их пишет агент по голосовой команде):

  {"watches": [
    {"id": "usd", "name": "Доллар", "type": "fiat", "asset": "USD", "every_days": 2,
     "mode": "change", "threshold_pct": 30, "base": "fixed", "base_value": 458.0, "base_date": "2026-12-07"},
    {"id": "btc-40k", "name": "Биткоин", "type": "crypto", "asset": "bitcoin", "every_days": 1,
     "mode": "level", "op": "<=", "value": 40000,
     "message": {"to": "Дима", "text": "Биткоин уже {value}"}, "notify_owner": true}
  ]}

type: ai — любая задача для ассистента: {"type": "ai", "name": …, "prompt": "Проверь, вышел ли …", "every_days": 7};
скрипт только собирает подошедшие в AI_TASKS_FILE, а workflow запускает по ним ассистента (repository_dispatch).
type: fiat — курс к тенге (USD, RUB, EUR, CNY…); crypto — id CoinGecko, цена в долларах.
mode: change — изменение на threshold_pct % от base_value (base: fixed — от момента создания, после срабатывания
от нового уровня) или от прошлой проверки (base: last); level — цена пересекла value (op: >= или <=),
после срабатывания наблюдение удаляется.

Пишет: сообщения владельцу — в stdout (их шлёт бот), сообщения другим — в .outbox/telegram.json (шлёт tg.py).
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import date
from pathlib import Path

DATA = Path(os.environ.get("DATA_DIR") or Path.cwd())
WATCH_FILE = DATA / "99 🔧 Служебное" / "watch.json"
OUTBOX = DATA / ".outbox" / "telegram.json"
AI_TASKS = Path(os.environ.get("AI_TASKS_FILE") or DATA / ".outbox" / "ai_tasks.json")


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "assistant-watch/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


_fiat: dict | None = None


def price(w: dict) -> float:
    global _fiat
    if w["type"] == "crypto":
        data = get_json(f"https://api.coingecko.com/api/v3/simple/price?ids={w['asset']}&vs_currencies=usd")
        return float(data[w["asset"]]["usd"])
    if _fiat is None:
        _fiat = get_json("https://open.er-api.com/v6/latest/USD")["rates"]
    return float(_fiat["KZT"]) / float(_fiat[w["asset"].upper()])


def fmt(w: dict, v: float) -> str:
    if w["type"] == "crypto":
        return f"{v:,.0f}$".replace(",", " ") if v >= 100 else f"{v:.2f}$"
    return (f"{v:.2f} ₸" if v < 10 else f"{v:.1f} ₸").replace(".", ",")


MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()


def ru_date(iso: str | None) -> str:
    if not iso:
        return "прошлой проверки"
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]}"


def check(w: dict, v: float, today: date) -> str | None:
    """Текст для владельца, если сработало; меняет w (база, флаг удаления)."""
    if w.get("mode") == "level":
        hit = v >= w["value"] if w.get("op", ">=") == ">=" else v <= w["value"]
        if hit:
            w["_done"] = True
            arrow = "📈" if w.get("op", ">=") == ">=" else "📉"
            return f"{arrow} {w['name']}: {fmt(w, v)} — достиг уровня {fmt(w, w['value'])}"
        return None
    ref = w.get("base_value") if w.get("base", "fixed") == "fixed" else w.get("last_value")
    if not ref:
        w["base_value"], w["base_date"] = v, today.isoformat()
        return None
    pct = (v - ref) / ref * 100
    if abs(pct) < float(w.get("threshold_pct", 5)):
        return None
    since = w.get("base_date") if w.get("base", "fixed") == "fixed" else w.get("last_check")
    verb = "вырос" if pct > 0 else "упал"
    arrow = "📈" if pct > 0 else "📉"
    pct_s = f"{abs(pct):.1f}".replace(".", ",")
    text = f"{arrow} {w['name']} {verb} на {pct_s}% с {ru_date(since)}: {fmt(w, ref)} → {fmt(w, v)}"
    if w.get("base", "fixed") == "fixed":
        w["base_value"], w["base_date"] = v, today.isoformat()
    if w.get("once"):
        w["_done"] = True
    return text


def main() -> None:
    if not WATCH_FILE.exists():
        return
    data = json.loads(WATCH_FILE.read_text(encoding="utf-8") or "{}")
    watches = data.get("watches", [])
    today = date.today()
    owner, outbox, ai = [], [], []
    for w in watches:
        last = w.get("last_check")
        if last and (today - date.fromisoformat(last)).days < int(w.get("every_days", 1)):
            continue
        if w.get("type") == "ai":
            ai.append(w["prompt"])
            w["last_check"] = today.isoformat()
            continue
        try:
            v = price(w)
        except Exception as e:  # noqa: BLE001 — источник недоступен: проверим в следующий раз
            print(f"watch: {w.get('id')}: курс не получен ({e})", file=sys.stderr)
            continue
        text = check(w, v, today)
        w["last_check"], w["last_value"] = today.isoformat(), round(v, 6)
        if not text:
            continue
        msg = w.get("message")
        if msg and msg.get("to"):
            outbox.append({"to": msg["to"], "text": msg.get("text", "{name}: {value}").format(name=w["name"], value=fmt(w, v))})
        if w.get("notify_owner", True) or not msg:
            owner.append(text + (f" — пишу «{msg['to']}»" if msg and msg.get("to") else ""))
    done = [w for w in watches if w.get("_done")]
    data["watches"] = [w for w in watches if not w.get("_done")]
    WATCH_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if outbox:
        OUTBOX.parent.mkdir(exist_ok=True)
        OUTBOX.write_text(json.dumps(outbox[:3], ensure_ascii=False), encoding="utf-8")
    if ai:
        AI_TASKS.parent.mkdir(exist_ok=True)
        AI_TASKS.write_text(json.dumps(ai, ensure_ascii=False), encoding="utf-8")
    for line in owner:
        print(line)
    for w in done:
        print(f"✔️ Слежение «{w['name']}» выполнено и снято")


if __name__ == "__main__":
    main()
