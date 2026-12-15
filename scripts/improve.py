#!/usr/bin/env python3
"""Доработка ассистента голосом: «Клод, сделай так, чтобы …» → план с кнопками в Telegram → код → PR → мёрж.

  CMD_TEXT="…" python3 scripts/improve.py detect   # код 0 и текст просьбы (без «Клод»), если это доработка
  python3 scripts/improve.py run                    # весь цикл (actions/improve), запускать из корня данных

Цикл: Claude (Opus) читает код и пишет план → бот присылает его с кнопками «Делай / Дополнить / Отмена» и ждёт
ответа (getUpdates, кнопки и текст только от владельца) → «Дополнить» или просто текст в чат — план
пересобирается → «Делай» — та же сессия Claude пишет код в клоне репозитория кода и делает коммит (без пуша:
ключа у неё нет) → скрипт пушит ветку, открывает PR, мёржит → итог боту и в «7 🤖 Ассистент/Доработки голосом.md».

Окружение для run: REQUEST, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, CLAUDE_CODE_OAUTH_TOKEN, ASSISTANT_DEV_TOKEN
(PAT: Contents и Pull requests — запись в репозиторий кода), CODE_DIR (клон кода), CODE_REPO (owner/name),
RUNNER_TEMP, RUN_URL; необязательно IMPROVE_MODEL (по умолчанию opus), IMPROVE_WAIT_MIN (по умолчанию 30).
"""
from __future__ import annotations

import base64
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

# Как Siri записывает «Claude» по-русски и по-английски. Слово должно стоять первым (или после «эй/слушай»):
# так обычные команды со словом «клод» в середине не превращаются в доработку.
TRIGGERS = {"клод", "клоуд", "клауд", "клот", "клоод", "claude", "cloud", "clod", "klod", "claud"}
LEADS = {"эй", "слушай", "окей", "ok", "hey", "привет"}
EXTRA_PHRASES = ("доработай ассистента", "доработай себя", "улучши ассистента")

NOTE = Path("7 🤖 Ассистент/Доработки голосом.md")
NOTE_HEAD = """# Доработки голосом

Что ассистент сам доработал в своём коде по команде «Клод, …». Перепроверить — в чате Claude Code:
«перепроверь доработки голосом» (порядок — в CLAUDE.md репозитория кода). После проверки «Проверено: нет» → дата.
"""
BUTTONS = [("✅ Делай", "go"), ("✏️ Дополнить", "add"), ("❌ Отмена", "cancel")]


# ---------- распознавание ----------

def detect(text: str) -> str | None:
    """Просьба без обращения, если команда — доработка ассистента; иначе None."""
    low = text.lower().replace("ё", "е")
    for phrase in EXTRA_PHRASES:
        if low.lstrip(" ,.!—-").startswith(phrase):
            return text.strip()
    words = list(re.finditer(r"[a-zа-я]+", low))
    for i, m in enumerate(words[:2]):
        if m.group() in TRIGGERS and (i == 0 or words[0].group() in LEADS):
            rest = text[m.end():].lstrip(" ,.:;!?—-")
            return rest if rest.strip() else None
    return None


# ---------- Telegram ----------

class TgError(Exception):
    def __init__(self, code: int, body: str):
        super().__init__(f"Telegram {code}: {body[:300]}")
        self.code = code


def tg(method: str, **params):
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{method}",
        data=json.dumps(params).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        raise TgError(e.code, e.read().decode(errors="replace")) from None


def chat() -> str:
    return os.environ["TELEGRAM_CHAT_ID"]


def say(text: str, **extra) -> dict:
    if len(text) > 4000:
        text = text[:4000] + "…"
    return tg("sendMessage", chat_id=chat(), text=text, disable_web_page_preview=True, **extra)


def keyboard(tag: str) -> dict:
    return {"inline_keyboard": [[{"text": t, "callback_data": f"imp:{tag}:{a}"} for t, a in BUTTONS]]}


def drop_buttons(msg_id: int, note: str = "") -> None:
    try:
        tg("editMessageReplyMarkup", chat_id=chat(), message_id=msg_id, reply_markup={"inline_keyboard": []})
        if note:
            say(note, reply_parameters={"message_id": msg_id})
    except TgError as e:
        print(f"::warning::{e}")


def wait_answer(tag: str, msg_id: int, minutes: float) -> tuple[str, str]:
    """Ждать ответа на план: ('go'|'cancel'|'timeout', '') или ('add', текст дополнения).

    getUpdates без offset: параллельная доработка (у неё свой tag) тоже видит свои нажатия; подтверждаем
    (offset) только обработанные нами обновления. Принимаем только от владельца (TELEGRAM_CHAT_ID).
    """
    deadline, since = time.time() + minutes * 60, time.time() - 5
    seen: set[int] = set()
    asked: int | None = None  # сообщение «Напиши, что добавить»
    while time.time() < deadline:
        try:
            updates = tg("getUpdates", timeout=0, allowed_updates=["message", "callback_query"])
        except TgError as e:
            if e.code == 409:  # webhook или чужой getUpdates в эту же секунду
                if "webhook" in str(e).lower():
                    raise RuntimeError("у бота включён webhook — кнопки читать нельзя (deleteWebhook)") from None
                time.sleep(3)
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5)
            continue
        for u in updates:
            uid = u["update_id"]
            if uid in seen:
                continue
            seen.add(uid)
            if cq := u.get("callback_query"):
                parts = (cq.get("data") or "").split(":")
                if str(cq["from"]["id"]) != chat() or len(parts) != 3 or parts[:2] != ["imp", tag]:
                    continue
                confirm(uid)
                action = parts[2]
                tg("answerCallbackQuery", callback_query_id=cq["id"],
                   text={"go": "Делаю", "cancel": "Отменено", "add": "Жду дополнение"}.get(action, ""))
                if action == "add":
                    asked = say("✏️ Напиши, что добавить или изменить (можно диктовкой с клавиатуры).",
                                reply_markup={"force_reply": True})["message_id"]
                    continue
                return action, ""
            m = u.get("message")
            if not m or str(m["chat"]["id"]) != chat() or m.get("date", 0) < since:
                continue
            reply_to = (m.get("reply_to_message") or {}).get("message_id")
            if reply_to not in (None, msg_id, asked):
                continue  # ответ на другое сообщение — не нам
            confirm(uid)
            if m.get("text"):
                return "add", m["text"]
            if m.get("voice") or m.get("audio"):
                say("🎤 Голосовые не разбираю — надиктуй текстом (микрофон на клавиатуре).")
        time.sleep(2)
    return "timeout", ""


def confirm(update_id: int) -> None:
    try:
        tg("getUpdates", offset=update_id + 1, limit=1, timeout=0)
    except TgError:
        pass


# ---------- Claude ----------

def sys_prompt() -> str:
    data = Path.cwd()
    return f"""Ты дорабатываешь собственный код голосового ассистента по просьбе его владельца. Просьба надиктована
голосом (возможны ошибки распознавания). Владелец не программирует и общается только через Telegram-бота: пиши ему
по-русски, коротко, без markdown (обычный текст, списки — «1.», «•»).

Текущая папка — клон репозитория кода {os.environ.get('CODE_REPO', '')} (ветка main); правила разработки — CLAUDE.md
(прочитай его первым). Данные владельца (хранилище Obsidian, личные настройки «98 ⚙️ Настройки/») — {data}.
Личное (имена, контакты, свои папки, стиль) в код не пиши: оно — в настройках данных. Если просьба только про
личное поведение (например, свой сценарий), меняй «98 ⚙️ Настройки/» в данных, а не код.
"""


PLAN_TASK = """Сейчас только план, ничего не меняй. Изучи нужные файлы и ответь сообщением для владельца
(до 1500 символов):
Как понял: одно-два предложения.
Сделаю: 2–6 пунктов простыми словами (не названия файлов, а что изменится для владельца).
Вопросы: только если без ответа можно сделать не то; у каждого — вариант по умолчанию («если не скажешь — …»).
Если просьба невыполнима или вредна — так и скажи и предложи, что можно вместо неё.

Просьба: """

DEV_TASK = """Владелец подтвердил план — делай. Работаешь автономно: спросить больше нельзя, на неясное — разумный
вариант по умолчанию из плана. Правила:
• Работай в текущей папке, ветка уже создана. Сделай ровно один коммит: заголовок в стиле истории репозитория
  («feat: …», «fix: …», «perf: …», «docs: …» — по-русски, что изменилось для владельца), в теле — 2–5 строк.
  Не пушь и не открывай PR — это сделает скрипт после тебя.
• Обязательно опиши новую или изменённую возможность в docs/capabilities.md (как требует CLAUDE.md).
• Проверь: синтаксис изменённых скриптов; если менялось поведение агента — прогони 1–2 команды на новом коде:
  DATA_DIR={data} scripts/try_command.sh "текст команды" (ничего не отправляет, данные не трогает) и посмотри ответ.
• Быстрые команды iPhone: правь по shortcuts/CLAUDE.md; владельцу нужно будет пересобрать их на Mac — напиши это.
• Личные настройки — в {data}/98 ⚙️ Настройки/ (их сохранит скрипт). Секреты, workflow данных и чужое не трогай.
• Если сделать нельзя — ничего не коммить и объясни почему.
Последнее сообщение — отчёт владельцу (до 800 символов, без markdown): что сделано, как этим пользоваться (пример
фразы), что проверить; если нужны действия на Mac или в настройках — что именно."""


def claude(prompt: str, *, resume: str | None, tools: str, max_turns: int, log: Path, timeout_min: int) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in {"ASSISTANT_DEV_TOKEN", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GH_TOKEN", "GITHUB_TOKEN"}}
    env["IS_SANDBOX"] = "1"
    cmd = ["claude", "-p", prompt, "--model", os.environ.get("IMPROVE_MODEL") or "opus",
           "--append-system-prompt", sys_prompt(), "--disable-slash-commands", "--tools", tools,
           "--permission-mode", "bypassPermissions", "--add-dir", str(Path.cwd()),
           "--max-turns", str(max_turns), "--output-format", "stream-json", "--verbose"]
    if resume:
        cmd += ["--resume", resume]
    start = log.stat().st_size if log.exists() else 0
    with log.open("a") as out:
        subprocess.run(cmd, cwd=os.environ["CODE_DIR"], env=env, stdout=out, timeout=timeout_min * 60)
    result = {}
    with log.open() as f:  # только вывод этого запуска
        f.seek(start)
        lines = f.read().splitlines()
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "result":
            result = ev
    return result


# ---------- git и GitHub ----------

def git(*args: str, check: bool = True) -> str:
    return subprocess.run(["git", "-C", os.environ["CODE_DIR"], *args], check=check,
                          capture_output=True, text=True).stdout.strip()


def gh(method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{os.environ['CODE_REPO']}/{path}", method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {os.environ['ASSISTANT_DEV_TOKEN']}",
                 "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GitHub {method} {path}: {e.code} {e.read().decode(errors='replace')[:300]}") from None


def publish(branch: str) -> dict:
    """Запушить ветку, открыть PR и смёржить. → {pr, url, merged, title}."""
    title = git("log", "-1", "--format=%s")
    body = git("log", "-1", "--format=%b")
    auth = base64.b64encode(f"x-access-token:{os.environ['ASSISTANT_DEV_TOKEN']}".encode()).decode()
    subprocess.run(["git", "-C", os.environ["CODE_DIR"], "-c", f"http.extraHeader=Authorization: Basic {auth}",
                    "push", "-q", f"https://github.com/{os.environ['CODE_REPO']}", f"HEAD:refs/heads/{branch}"],
                   check=True)
    pr = gh("POST", "pulls", {
        "title": title, "head": branch, "base": "main",
        "body": f"{body}\n\nСделано голосом («Клод, …») — ассистент сам по подтверждённому плану.\n\n"
                f"Прогон: {os.environ.get('RUN_URL', '')}\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)"})
    n = pr["number"]
    try:
        gh("POST", f"issues/{n}/labels", {"labels": ["голосом"]})
    except RuntimeError as e:
        print(f"::warning::{e}")
    merged = False
    for attempt in range(5):  # GitHub сначала считает, можно ли мёржить
        try:
            gh("PUT", f"pulls/{n}/merge", {"merge_method": "squash", "commit_title": f"{title} (#{n})"})
            merged = True
            break
        except RuntimeError as e:
            print(f"::warning::{e}")
            time.sleep(5 * (attempt + 1))
    if merged:
        try:
            gh("DELETE", f"git/refs/heads/{branch}")
        except RuntimeError:
            pass
    return {"pr": n, "url": pr["html_url"], "merged": merged, "title": title}


# ---------- записи ----------

def record(request: str, status: str, summary: str = "", pr: dict | None = None) -> int:
    """Запись в «Доработки голосом.md»; → номер доработки."""
    text = NOTE.read_text() if NOTE.exists() else NOTE_HEAD
    n = len(re.findall(r"^## №\d+", text, re.M)) + 1
    title = (pr or {}).get("title") or request[:80]
    lines = [f"\n## №{n} · {datetime.now():%Y-%m-%d %H:%M} · {title}", "",
             f"- Команда: «{request.strip()}»", f"- Итог: {status}"]
    if pr:
        lines.append(f"- PR: [#{pr['pr']}]({pr['url']})")
    lines.append("- Проверено: нет")
    if summary:
        lines += ["", *[f"> {s}" for s in summary.strip().splitlines()]]
    NOTE.parent.mkdir(parents=True, exist_ok=True)
    NOTE.write_text(text.rstrip("\n") + "\n" + "\n".join(lines) + "\n")
    return n


def journal(request: str, result: str) -> None:
    """Строка в журнал команд — как у обычных команд (память «что я просил»)."""
    log = Path("99 🔧 Служебное/log") / f"{datetime.now():%Y-%m}.md"
    log.parent.mkdir(parents=True, exist_ok=True)
    if not log.exists():
        log.write_text(f"# Журнал команд — {datetime.now():%Y-%m}\n\n| Дата | Команда | Результат |\n|---|---|---|\n")
    clean = lambda s, k: re.sub(r"\s+", " ", s).replace("|", "\\|").strip()[:k]
    with log.open("a") as f:
        f.write(f"| {datetime.now():%Y-%m-%d %H:%M} | Клод, {clean(request, 290)} | {clean(result, 200)} |\n")


# ---------- цикл ----------

def run() -> int:
    request = os.environ["REQUEST"].strip()
    tmp = Path(os.environ.get("RUNNER_TEMP", "/tmp"))
    log = tmp / "claude.jsonl"
    reply = tmp / "reply.txt"
    tag = secrets.token_hex(3)
    wait_min = float(os.environ.get("IMPROVE_WAIT_MIN") or 30)
    read_tools = "Read,Glob,Grep,WebSearch,WebFetch"

    def finish(text: str, status: str, summary: str = "", pr: dict | None = None, note: bool = True) -> int:
        if note:
            n = record(request, status, summary, pr)
            text = text.replace("{n}", str(n))
        reply.write_text(text)
        journal(request, text.splitlines()[0])
        say(text)
        return 0

    try:
        for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ASSISTANT_DEV_TOKEN"):
            if not os.environ.get(name):
                return finish(f"⚠️ Доработка голосом не настроена: нет секрета {name} в репозитории данных.",
                              "не настроено", note=False)
        res = claude(PLAN_TASK + request, resume=None, tools=read_tools, max_turns=40, log=log, timeout_min=15)
        session, plan = res.get("session_id"), (res.get("result") or "").strip()
        if not plan or res.get("is_error"):
            raise RuntimeError(f"не получился план ({res.get('subtype', 'нет ответа')})")
        while True:
            msg = say(f"🛠 Доработка: «{request[:300]}»\n\n{plan}", reply_markup=keyboard(tag))
            action, text = wait_answer(tag, msg["message_id"], wait_min)
            if action == "add":
                drop_buttons(msg["message_id"])
                say("🔄 Учту и пересоберу план…")
                request_add = f"Дополнение владельца к просьбе: {text}\nОбнови план (тот же формат)."
                res = claude(request_add, resume=session, tools=read_tools, max_turns=30, log=log, timeout_min=15)
                session = res.get("session_id") or session
                plan = (res.get("result") or plan).strip()
                request = f"{request} (дополнение: {text.strip()})"
                continue
            drop_buttons(msg["message_id"])
            if action == "cancel":
                return finish("❌ Доработку отменил — ничего не менял.", "отменено", note=False)
            if action == "timeout":
                return finish(f"⏰ Не дождался ответа за {wait_min:.0f} мин — ничего не менял. "
                              "Скажи «Клод, …» ещё раз, когда будет удобно.", "нет ответа", note=False)
            break

        say("⏳ Делаю. Обычно 5–20 минут — пришлю итог.")
        git("checkout", "-q", "-b", f"voice-{tag}")
        base = git("rev-parse", "HEAD")
        dev_tools = "Bash,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch,Agent,TodoWrite"
        res = claude(DEV_TASK.format(data=Path.cwd()), resume=session, tools=dev_tools, max_turns=200, log=log,
                     timeout_min=70)
        if not res.get("result") and session:  # сессия не продолжилась — заново, с планом в тексте
            res = claude(f"Просьба: {request}\n\nСогласованный план:\n{plan}\n\n{DEV_TASK.format(data=Path.cwd())}",
                         resume=None, tools=dev_tools, max_turns=200, log=log, timeout_min=70)
        report = (res.get("result") or "").strip() or "(отчёта нет)"
        if git("status", "--porcelain"):  # забыл закоммитить — коммитим сами
            git("add", "-A")
            git("commit", "-q", "-m", f"feat: {request[:60]}", "-m", "Доработка голосом.")
        if git("rev-parse", "HEAD") == base:
            status = "только настройки" if subprocess.run(["git", "status", "--porcelain"], capture_output=True,
                                                          text=True).stdout.strip() else "без изменений"
            return finish(f"ℹ️ Доработка №{{n}}: код не менял.\n\n{report}", status, report)
        kind = m.group(1) if (m := re.match(r"(fix|perf|docs|feat)\b", git("log", "-1", "--format=%s"))) else "feat"
        pr = publish(f"{kind}/voice-{datetime.now():%Y%m%d}-{tag}")
        if pr["merged"]:
            return finish(f"✅ Доработка №{{n}} готова и влита — работает со следующей команды.\n\n{report}\n\n"
                          f"PR: {pr['url']}", "✅ влито", report, pr)
        return finish(f"⚠️ Доработка №{{n}}: код готов, но влить не вышло (конфликт?) — PR открыт: {pr['url']}\n\n"
                      f"{report}", "⚠️ PR не влит", report, pr)
    except Exception as e:  # noqa: BLE001 — владельцу важен любой сбой
        print(f"::error::{e}")
        try:
            return finish(f"💥 Доработка не удалась: {e}\nЛог: {os.environ.get('RUN_URL', '')}", f"💥 ошибка: {e}",
                          note=bool(os.environ.get("ASSISTANT_DEV_TOKEN")))
        except Exception as e2:  # noqa: BLE001
            print(f"::error::{e2}")
        return 1


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "detect":
        req = detect(os.environ.get("CMD_TEXT", ""))
        if req is None:
            sys.exit(1)
        print(req)
        sys.exit(0)
    if mode == "run":
        sys.exit(run())
    print(__doc__)
    sys.exit(2)
