#!/usr/bin/env python3
"""Telegram от имени владельца (через его аккаунт, MTProto / Telethon).

  python3 scripts/tg.py login               — один раз на своём компьютере: войти и получить строку сессии
  python3 scripts/tg.py send-outbox FILE    — в CI: отправить сообщения, которые подготовил агент
  python3 scripts/tg.py contacts            — проверить, кого видит ассистент (локально, с TG_* в окружении)
  python3 scripts/tg.py dupes               — контакты с одинаковыми именами (локально, с TG_* в окружении)
  python3 scripts/tg.py groups              — группы, куда владелец чаще пишет, и чем мешают их названия

`98 ⚙️ Настройки/Контакты Telegram.json` в репозитории данных: ключ — как владелец называет человека, `to` — @ник или id, либо `contact` — имя контакта
как оно записано в Telegram («Саня»), либо `chat` — название группы/канала. Записи из этого файла приоритетнее: если имя
подходит нескольким контактам, а одному из них оно задано здесь, сообщение уходит ему.

Группы и каналы (где владелец может писать) — из его чатов в Telegram. Чтобы случайно не написать в группу вместо
человека, группа подходит только по точному названию (с точностью до падежей и эмодзи), а по части названия —
только если просили именно в группу: `"group": true` в элементе или «группа/чат/канал …» в `to`.

Элемент .outbox/telegram.json: {"to": "Маша", "text": "…"}; необязательно "group": true — получатель группа/канал; "files": [".inbox/1.jpg", …] — фото/файлы
(до 10, только из репозитория данных), "at": "2026-12-11T09:00" — отложенная отправка (время владельца, TZ):
сообщение ляжет в «Запланированные» чата, и Telegram отправит его сам.

Отправленное и запланированное записывается целиком в `99 🔧 Служебное/telegram/ГГГГ-ММ.md` данных: агент берёт
оттуда текст для «отправь Саше то же, что Маше» (журнал команд обрезает текст).

Секреты (TG_API_ID, TG_API_HASH, TG_SESSION) есть только у шага отправки в workflow, агенту они недоступны.
Писать можно только людям из контактов Telegram владельца и из этого файла.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(os.environ.get("DATA_DIR") or Path.cwd())
ALIASES_FILE = Path(os.environ.get("TG_CONTACTS") or DATA / "98 ⚙️ Настройки" / "Контакты Telegram.json")
MAX_MESSAGES = 10
MAX_TEXT = 4000
MAX_FILES = 10
MAX_SCHEDULE = timedelta(days=365)  # дальше Telegram не планирует
# Откуда можно отправлять файлы: вложения команды и заметки; не настройки, не журналы и не служебное.
DENY_DIRS = ("98 ⚙️ Настройки", "99 🔧 Служебное")
SENT_DIR = DATA / "99 🔧 Служебное" / "telegram"

# Постоянное «устройство», чтобы входы из разных мест выглядели как одна и та же сессия.
DEVICE = dict(
    device_model="Assistant",
    system_version="GitHub Actions",
    app_version="1.0",
    lang_code="ru",
    system_lang_code="ru",
)

# ── Поиск получателя ─────────────────────────────────────────────────────────

_ENDINGS = re.compile(r"(ой|ей|ою|ею|ом|ем|ам|ям|а|я|у|ю|е|и|ы|ь|й|о)$")


def norm(s: str) -> str:
    s = s.lower().replace("ё", "е").lstrip("@")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def stem(word: str) -> str:
    """Грубо срезает падежное окончание: Маше/Машу/Машей → маш."""
    return _ENDINGS.sub("", word) if len(word) > 3 else word


_LAT = [("shch", "щ"), ("sch", "щ"), ("sh", "ш"), ("ch", "ч"), ("zh", "ж"), ("kh", "х"), ("ts", "ц"),
        ("ya", "я"), ("yu", "ю"), ("yo", "е"), ("ye", "е"), ("a", "а"), ("b", "б"), ("c", "к"), ("d", "д"),
        ("e", "е"), ("f", "ф"), ("g", "г"), ("h", "х"), ("i", "и"), ("j", "дж"), ("k", "к"), ("l", "л"),
        ("m", "м"), ("n", "н"), ("o", "о"), ("p", "п"), ("q", "к"), ("r", "р"), ("s", "с"), ("t", "т"),
        ("u", "у"), ("v", "в"), ("w", "в"), ("x", "кс"), ("y", "й"), ("z", "з")]


def translit(s: str) -> str:
    """Латиница → кириллица, грубо: Dima → дима, Sasha → саша (голосом имена приходят кириллицей)."""
    s = s.lower()
    for a, b in _LAT:
        s = s.replace(a, b)
    return s


def score(query: str, names: list[str]) -> float:
    """2 — точное совпадение имени/ника/псевдонима; 1.5 — то же с учётом падежей; 1 — все слова запроса есть
    в имени (с учётом падежей, предлоги не в счёт); 0 — нет."""
    q = norm(query)
    if not q:
        return 0
    normed = [norm(n) for n in names if n]
    normed += [t for t in (translit(n) for n in normed) if t not in normed]
    if q in normed:
        return 2
    q_stems = {stem(w) for w in q.split() if len(w) >= 3}
    if not q_stems:
        return 0
    if any({stem(w) for w in n.split() if len(w) >= 3} == q_stems for n in normed):
        return 1.5
    name_stems = {stem(w) for n in normed for w in n.split()}
    if all(s in name_stems for s in q_stems):
        return 1
    return 0


_GROUP_WORD = re.compile(r"^\s*(?:в\s+)?(?:группу|группа|группе|чат|чате|канал|канале|беседу|беседа|беседе)\s+", re.I)


def split_group(to: str) -> tuple[str, bool]:
    """«группа Волки» / «в чат Волки» → («Волки», True)."""
    rest = _GROUP_WORD.sub("", to, count=1)
    rest = rest.strip(" «»\"'")
    return (rest, True) if rest != to and rest else (to, False)


def pick(query: str, candidates: list[dict], group: bool = False) -> tuple[dict | None, list[dict]]:
    """Один лучший кандидат или (None, все подходящие) — тогда не отправляем.
    group — просили именно в группу/канал: ищем только среди них, и по части названия тоже."""
    pool = [c for c in candidates if c.get("group")] if group else candidates
    scored = []
    for c in pool:
        s = score(query, c["names"])
        if c.get("group") and not group and not c.get("pinned") and s < 1.5:
            s = 0  # «Маша» не должна уйти в группу «ДР Маши»
        scored.append((s, c))
    best = max((s for s, _ in scored), default=0)
    if best == 0:
        return None, []
    top = [c for s, c in scored if s == best]
    # Один и тот же человек может быть и в контактах, и в псевдонимах.
    uniq = {c["key"]: c for c in top}
    if len(uniq) == 1:
        return next(iter(uniq.values())), []
    # Несколько подходят, но владелец закрепил имя за одним в «Контакты Telegram.json» — ему.
    pinned = {c["key"]: c for c in top if c.get("pinned")}
    if len(pinned) == 1:
        return uniq[next(iter(pinned))], []
    return None, list(uniq.values())


def load_aliases() -> dict:
    if not ALIASES_FILE.exists():
        return {}
    data = json.loads(ALIASES_FILE.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


def user_label(u) -> str:
    name = " ".join(x for x in (u.first_name, u.last_name) if x) or "без имени"
    return f"{name} (@{u.username})" if u.username else name


def is_group(ent) -> bool:
    return not hasattr(ent, "first_name")  # Chat или Channel, а не User


def entity_label(ent) -> str:
    if not is_group(ent):
        return user_label(ent)
    kind = "канал" if getattr(ent, "broadcast", False) else "группа"
    return f"{kind} «{getattr(ent, 'title', '') or ent.id}»"


def entity_key(ent):
    return ("g", ent.id) if is_group(ent) else ent.id


def can_write(ent) -> bool:
    """Группа, где владелец участник, или канал, где он может публиковать."""
    if getattr(ent, "left", False) or getattr(ent, "deactivated", False) or getattr(ent, "migrated_to", None):
        return False
    if getattr(ent, "broadcast", False):
        rights = getattr(ent, "admin_rights", None)
        return bool(getattr(ent, "creator", False) or (rights and rights.post_messages))
    return True


async def build_groups(client) -> list[dict]:
    out = []
    try:
        async for d in client.iter_dialogs(limit=1000):
            ent = d.entity
            if not is_group(ent) or not can_write(ent) or not getattr(ent, "title", ""):
                continue
            out.append({"key": entity_key(ent), "entity": ent, "label": entity_label(ent),
                        "names": [ent.title], "group": True})
    except Exception as e:  # noqa: BLE001 — без групп люди всё равно найдутся
        print(f"Группы не загружены: {e}", file=sys.stderr)
    return out


async def build_candidates(client) -> list[dict]:
    from telethon.tl.functions.contacts import GetContactsRequest

    res = await client(GetContactsRequest(hash=0))
    out = []
    for u in res.users:
        if u.bot or u.deleted:
            continue
        full = " ".join(x for x in (u.first_name, u.last_name) if x)
        out.append(
            {"key": u.id, "entity": u, "label": user_label(u),
             "names": [u.first_name or "", u.last_name or "", full, u.username or ""]}
        )
    out += await build_groups(client)
    for name, spec in load_aliases().items():
        target = spec.get("to") if isinstance(spec, dict) else spec
        aliases = spec.get("aliases", []) if isinstance(spec, dict) else []
        contact = spec.get("contact") if isinstance(spec, dict) else None
        chat = spec.get("chat") if isinstance(spec, dict) else None
        if contact or chat:  # привязка к контакту или группе по имени, как оно записано в Telegram
            want = norm(contact or chat)
            found = [c for c in out if not c.get("pinned") and bool(c.get("group")) == bool(chat)
                     and want in {norm(n) for n in c["names"] if n}]
            if len(found) != 1:
                what = "группа" if chat else "контакт"
                print(f"Контакты Telegram.json: «{name}» → {what} «{contact or chat}»: найдено {len(found)}", file=sys.stderr)
                continue
            out.append({**found[0], "names": [name, *aliases], "pinned": True})
            continue
        if not target:
            continue
        try:
            ent = await client.get_entity(int(target) if str(target).lstrip("-").isdigit() else target)
        except Exception as e:  # noqa: BLE001
            print(f"Контакты Telegram.json: «{name}» → {target}: не найден ({e})", file=sys.stderr)
            continue
        out.append({"key": entity_key(ent), "entity": ent, "label": entity_label(ent), "names": [name, *aliases],
                    "pinned": True, "group": is_group(ent)})
    return out


def dupes_report(candidates: list[dict]) -> list[str]:
    """Контакты, у которых совпадает имя (первое слово) — им сообщение «по имени» не уйдёт без уточнения."""
    groups: dict[str, dict] = {}
    pinned_names = {norm(n) for c in candidates if c.get("pinned") for n in c["names"] if n}
    for c in candidates:
        if c.get("pinned") or c.get("group"):
            continue
        first = norm(c["names"][0] or c["names"][2]).split(" ")[0] if (c["names"][0] or c["names"][2]) else ""
        if first:
            groups.setdefault(first, {})[c["key"]] = c["label"]
    dup = {k: v for k, v in sorted(groups.items()) if len(v) > 1}
    if not dup:
        return ["✅ Одинаковых имён в контактах нет."]
    lines = [f"👥 Одинаковые имена в контактах ({len(dup)}):"]
    for first, people in list(dup.items())[:40]:
        mark = " — закреплено в «Контакты Telegram.json»" if first in pinned_names else ""
        lines.append(f"• {first.capitalize()}{mark}: " + "; ".join(people.values()))
    lines.append("Скажи разработчику, кому писать по каждому имени, а как называть остальных.")
    return lines


GROUPS_TOP = 15
GROUPS_SCAN = 60  # сколько последних чатов-групп проверять
GROUPS_DAYS = 30


def name_problems(c: dict, candidates: list[dict]) -> list[str]:
    """Чем название группы мешает найти её голосом."""
    title = c["names"][0]
    q = norm(title)
    if not re.search(r"[a-zа-я]", q):
        return ["в названии нет слов (одни эмодзи/цифры) — голосом не назвать"]
    out = []
    if re.search(r"[a-z]", q):
        out.append(f"латиница — голосом скажи «{translit(q)}»")
    if re.search(r"\d", q):
        out.append("цифры в названии — диктовка может записать их словами")
    if len(q.split()) > 3:
        out.append("длинное — говори «в группу …» и пару слов из названия")
    others = [o for o in candidates if o["key"] != c["key"] and not o.get("pinned")]
    people = [o["label"] for o in others if not o.get("group") and score(title, o["names"]) >= 1.5]
    if people:
        out.append(f"совпадает с контактом ({people[0]}) — без «в группу» не уйдёт")
    groups = [o["label"] for o in others if o.get("group") and score(title, o["names"]) >= 1.5]
    if groups:
        out.append(f"похожа на {groups[0]} — путаница")
    return out


async def groups_report(client, candidates: list[dict]) -> list[str]:
    """Группы, куда владелец писал за последние дни (по числу его сообщений), и проблемы их названий."""
    from telethon.tl.functions.messages import SearchRequest
    from telethon.tl.types import InputMessagesFilterEmpty, InputPeerSelf

    since = datetime.now(ZoneInfo("UTC")) - timedelta(days=GROUPS_DAYS)
    groups = [c for c in candidates if c.get("group") and not c.get("pinned")][:GROUPS_SCAN]
    counted = []
    for c in groups:
        try:
            res = await client(SearchRequest(
                peer=c["entity"], q="", filter=InputMessagesFilterEmpty(), min_date=since, max_date=None,
                offset_id=0, add_offset=0, limit=1, max_id=0, min_id=0, hash=0, from_id=InputPeerSelf()))
            n = getattr(res, "count", len(getattr(res, "messages", [])))
        except Exception:  # noqa: BLE001
            continue
        if n:
            counted.append((n, c))
    if not counted:
        return [f"👥 За {GROUPS_DAYS} дней ты не писал в группы (проверено последних {len(groups)})."]
    counted.sort(key=lambda x: -x[0])
    pinned = {c["key"]: c["names"][0] for c in candidates if c.get("pinned") and c.get("group")}
    lines = [f"👥 Группы, куда ты чаще пишешь (сообщений за {GROUPS_DAYS} дней):"]
    bad = 0
    for n, c in counted[:GROUPS_TOP]:
        probs = [] if c["key"] in pinned else name_problems(c, candidates)
        bad += bool(probs)
        mark = ("⚠️ " + "; ".join(probs) if probs else
                f"✅ закреплено как «{pinned[c['key']]}»" if c["key"] in pinned else "✅ ок")
        lines.append(f"• {c['label']} — {n}: {mark}")
    if bad:
        lines.append("Переименовывать группу не обязательно (это увидят все участники): скажи разработчику, "
                     "как ты её называешь, — он закрепит имя в «Контакты Telegram.json».")
    else:
        lines.append("Названия понятные — говори «напиши в группу …».")
    return lines


# ── Команды ──────────────────────────────────────────────────────────────────


def client_from_env():
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    missing = [k for k in ("TG_API_ID", "TG_API_HASH", "TG_SESSION") if not os.environ.get(k)]
    if missing:
        return None, missing
    return TelegramClient(
        StringSession(os.environ["TG_SESSION"]), int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"], **DEVICE
    ), []


def short(text: str, n: int = 300) -> str:
    return text if len(text) <= n else text[:n] + "…"


def safe_file(name: str) -> Path | None:
    """Путь к файлу внутри репозитория данных: вложения (.inbox/) или заметки; иначе None."""
    rel = Path(str(name).strip())
    if rel.is_absolute() or ".." in rel.parts or not rel.parts:
        return None
    top = rel.parts[0]
    if (top.startswith(".") and top != ".inbox") or top in DENY_DIRS:
        return None
    full = (DATA / rel).resolve()
    return full if full.is_file() and full.is_relative_to(DATA.resolve()) else None


def remember(who: str, it: dict, at: datetime | None) -> None:
    """Полный текст отправленного — в журнал сообщений (для «отправь ему то же, что ей»)."""
    try:
        now = datetime.now(ZoneInfo(os.environ.get("TZ") or "Asia/Almaty"))
        path = SENT_DIR / f"{now:%Y-%m}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        head = "" if path.exists() else (
            f"# Сообщения в Telegram — {now:%Y-%m}\n\nЧто ассистент отправил или запланировал от имени владельца "
            "(полный текст). Пишет workflow.\n"
        )
        status = f"запланировано на {at:%d.%m %H:%M}" if at else "отправлено"
        files = f" · файлов: {len(it['files'])}" if it.get("files") else ""
        body = "\n".join("> " + line for line in (it.get("text") or "(без текста)").splitlines())
        with path.open("a", encoding="utf-8") as f:
            f.write(f"{head}\n## {now:%Y-%m-%d %H:%M} → {who} (просили: {it['to']}) · {status}{files}\n\n{body}\n")
    except Exception as e:  # noqa: BLE001 — журнал не должен мешать отправке
        print(f"Журнал сообщений не записан: {e}", file=sys.stderr)


def parse_at(value) -> datetime | None:
    """«2026-12-11T09:00» во времени владельца (TZ) → aware datetime; None — отправить сразу."""
    if not value:
        return None
    dt = datetime.fromisoformat(str(value).strip())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(os.environ.get("TZ") or "Asia/Almaty"))
    now = datetime.now(dt.tzinfo)
    if dt <= now + timedelta(minutes=1):
        return None  # время уже наступило — отправляем сразу
    if dt - now > MAX_SCHEDULE:
        raise ValueError("Telegram планирует не дальше чем на год")
    return dt


def read_outbox(path: str) -> list[dict]:
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        raise ValueError("ожидался список сообщений")
    clean = []
    for it in items:
        if isinstance(it, dict) and it.get("report") in ("duplicates", "groups"):
            clean.append({"report": it["report"]})
            continue
        to, text = str(it.get("to", "")).strip(), str(it.get("text", "")).strip()
        to, group_word = split_group(to)
        names = it.get("files") or []
        names = [names] if isinstance(names, str) else list(names)
        files, bad = [], []
        for n in names[:MAX_FILES]:
            f = safe_file(n)
            (files if f else bad).append(f or str(n))
        if not to or not (text or files or bad):
            continue
        clean.append({"to": to, "text": text[:MAX_TEXT], "files": files, "bad_files": bad, "at": it.get("at"),
                      "group": bool(it.get("group")) or group_word})
    return clean


def describe(it: dict) -> str:
    """«текст» + 2 файла — для строки итога."""
    parts = [f"«{short(it['text'])}»"] if it.get("text") else []
    if it.get("files"):
        n = len(it["files"])
        parts.append(f"{n} {'файл' if n == 1 else 'файла' if n < 5 else 'файлов'}")
    return " + ".join(parts) or "—"


async def send_outbox(path: str) -> list[str]:
    try:
        items = read_outbox(path)
    except Exception as e:  # noqa: BLE001
        return [f"❌ Сообщения не отправлены: агент подготовил их с ошибкой ({e})"]
    if not items:
        return []
    lines = []
    if len(items) > MAX_MESSAGES:
        for it in items[MAX_MESSAGES:]:
            lines.append(f"❌ Не отправлено «{it.get('to', 'отчёт')}» (больше {MAX_MESSAGES} сообщений за раз): {describe(it)}")
        items = items[:MAX_MESSAGES]

    client, missing = client_from_env()
    if client is None:
        return lines + [
            f"⚠️ Telegram-аккаунт не подключён ({', '.join(missing)}), не отправлено «{it.get('to', 'отчёт')}»: {describe(it)}"
            for it in items
        ]

    try:
        await client.connect()
        if not await client.is_user_authorized():
            return lines + [
                f"❌ Сессия Telegram недействительна, нужен повторный вход (scripts/tg.py login). "
                f"Не отправлено «{it.get('to', 'отчёт')}»: {describe(it)}"
                for it in items
            ]
        candidates = await build_candidates(client)
        for it in items:
            if it.get("report") == "duplicates":
                lines += dupes_report(candidates)
                continue
            if it.get("report") == "groups":
                lines += await groups_report(client, candidates)
                continue
            who, many = pick(it["to"], candidates, it.get("group", False))
            if who is None:
                if many:
                    names = ", ".join(c["label"] for c in many[:5])
                    lines.append(f"⚠️ Не отправлено: «{it['to']}» — подходят несколько: {names}. {describe(it)}")
                elif it.get("group"):
                    lines.append(f"⚠️ Не отправлено: группы или канала «{it['to']}» нет в чатах. {describe(it)}")
                else:
                    lines.append(f"⚠️ Не отправлено: «{it['to']}» нет ни в контактах, ни среди групп. {describe(it)}")
                continue
            if it["bad_files"]:
                lines.append(f"⚠️ Не найдены или недоступны файлы для «{it['to']}»: {', '.join(it['bad_files'])}")
                if not it["text"] and not it["files"]:
                    continue
            try:
                at = parse_at(it.get("at"))
            except Exception as e:  # noqa: BLE001
                lines.append(f"❌ Не отправлено → {who['label']}: неверное время «{it.get('at')}» ({e}). {describe(it)}")
                continue
            try:
                if it["files"]:
                    files = [str(f) for f in it["files"]]
                    await client.send_file(who["entity"], files if len(files) > 1 else files[0],
                                           caption=it["text"] or None, schedule=at)
                else:
                    await client.send_message(who["entity"], it["text"], schedule=at)
                remember(who["label"], it, at)
                if at:
                    lines.append(f"🕘 Запланировано на {at:%d.%m %H:%M} → {who['label']}: {describe(it)}")
                else:
                    lines.append(f"📨 Отправлено → {who['label']}: {describe(it)}")
            except Exception as e:  # noqa: BLE001
                lines.append(f"❌ Не отправлено → {who['label']}: {type(e).__name__}. {describe(it)}")
    finally:
        await client.disconnect()
    return lines


async def login() -> None:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    print("api_id и api_hash: https://my.telegram.org → API development tools.")
    api_id = int(input("api_id: ").strip())
    api_hash = input("api_hash: ").strip()
    client = TelegramClient(StringSession(), api_id, api_hash, **DEVICE)
    await client.start()  # спросит телефон, код из Telegram и облачный пароль, если он есть
    me = await client.get_me()
    print(f"\nВошли как {user_label(me)}.")
    print("Строка сессии — это полный доступ к аккаунту. Сохрани её в секрет TG_SESSION и никому не показывай:\n")
    print(client.session.save())
    await client.disconnect()


async def dupes() -> None:
    client, missing = client_from_env()
    if client is None:
        sys.exit(f"Нет переменных: {', '.join(missing)}")
    async with client:
        print("\n".join(dupes_report(await build_candidates(client))))


async def groups() -> None:
    client, missing = client_from_env()
    if client is None:
        sys.exit(f"Нет переменных: {', '.join(missing)}")
    async with client:
        print("\n".join(await groups_report(client, await build_candidates(client))))


async def contacts() -> None:
    client, missing = client_from_env()
    if client is None:
        sys.exit(f"Нет переменных: {', '.join(missing)}")
    async with client:
        for c in await build_candidates(client):
            print(f"{c['label']}  ←  {', '.join(n for n in c['names'] if n)}")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "login":
        asyncio.run(login())
    elif cmd == "contacts":
        asyncio.run(contacts())
    elif cmd == "dupes":
        asyncio.run(dupes())
    elif cmd == "groups":
        asyncio.run(groups())
    elif cmd == "send-outbox" and len(sys.argv) == 3:
        for line in asyncio.run(send_outbox(sys.argv[2])):
            print(line)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
