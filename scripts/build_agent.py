#!/usr/bin/env python3
"""Собирает агента для запуска: ядро + включённые дополнения + личные настройки человека.

Использование: build_agent.py OUT_DIR   (запускать из корня репозитория данных или с DATA_DIR)
Окружение: DATA_DIR — репозиторий данных (по умолчанию текущая папка);
           DATA_REPO — owner/name репозитория данных (для ссылок на заметки), по умолчанию GITHUB_REPOSITORY.
Пишет в OUT_DIR: instructions.md (системный промпт), mcp.json, settings.json, env.txt (нужные MCP ключи),
           gemini/ (settings.json, GEMINI.md, policies/ — для AI_ENGINE=gemini, кладётся в ~/.gemini); печатает включённые дополнения.

Личные настройки — папка `98 ⚙️ Настройки/` в репозитории данных (всё необязательно):
  Правила.md          — личные правила: добавляются в конец инструкций;
  Дополнения.md       — чеклист `- [x] Кино` / `- [ ] Слежение` (по названию или id); нет в списке — по умолчанию
                        дополнения (`default` в addon.json); нет файла — все дополнения по умолчанию;
  Сценарии/<X>.md     — X = название или id дополнения → личные уточнения к нему; иначе — свой сценарий
                        (строка таблицы — из front matter `intent:` и `examples:`, иначе из заголовка);
                        `выключено: да` в front matter — не применять. Пишет их сам агент по «научись» (learn.md);
  mcp.json            — свои MCP-серверы ({"mcpServers": {...}}), ключи — в секретах своего GitHub.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("DATA_DIR") or Path.cwd()).resolve()
SETTINGS = "98 ⚙️ Настройки"
MARK = "<!-- addons -->"


def rel(p: Path) -> str:
    return os.path.relpath(p, DATA)


def front_matter(text: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    if not m:
        return {}, text
    meta = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        if v:
            meta[k.strip()] = v.strip().strip("\"'")
    return meta, text[m.end():]


def cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def load_addons() -> dict[str, dict]:
    addons = {}
    for f in sorted((CODE / "addons").glob("*/addon.json")):
        a = json.loads(f.read_text(encoding="utf-8"))
        a["id"] = f.parent.name
        a["skill"] = f.parent / "skill.md"
        addons[a["id"]] = a
    return dict(sorted(addons.items(), key=lambda kv: (kv[1].get("order", 1000), kv[0])))


def key(s: str) -> str:
    return s.strip().lower().replace("ё", "е")


def enabled(addons: dict[str, dict], personal: Path) -> list[str]:
    choice: dict[str, bool] = {}
    f = personal / "Дополнения.md"
    if f.exists():
        names = {key(a["title"]): i for i, a in addons.items()} | {key(i): i for i in addons}
        for m in re.finditer(r"^\s*[-*] \[([ xX])\]\s*([^—\-\n(]+)", f.read_text(encoding="utf-8"), re.M):
            i = names.get(key(m.group(2)))
            if i:
                choice[i] = m.group(1) != " "
    return [i for i, a in addons.items() if choice.get(i, a.get("default", True))]


GEMINI_NOTE = """# Движок: Gemini CLI — как работать

Ты — не помощник программиста, а личный ассистент: выполняешь одну голосовую команду и отвечаешь владельцу.
Никто не ответит на твои вопросы и не подтвердит план — **не спрашивай, не предлагай, не жди: делай**.

- Инструменты в инструкциях и сценариях названы как в Claude Code; у тебя это: Read → read_file,
  Write → write_file, Edit → replace, Glob → glob, Grep → grep_search, WebSearch → google_web_search,
  WebFetch → web_fetch. Агентов-помощников (Agent) нет — делай сам.
- Сначала прочитай файл сценария из таблицы (`.assistant/…/skill.md`) и следуй ему **буквально**: формат строк,
  заголовки, front matter, чеклисты `- [ ]`, JSON — точь-в-точь как в примерах сценария.
- Код в `.assistant/` не изучай и не предлагай правок — читай только сценарии из таблицы.
- Имена папок и файлов копируй **посимвольно** из снимка в промпте — с номером и эмодзи (`3 🎬 Кино`,
  `98 ⚙️ Настройки`). Не пересоздавай похожую папку с другим эмодзи или без него.
- Дописать в существующий файл: прочитай его, затем replace с точным куском текста (последняя строка списка) или
  write_file с **полным** прежним содержимым плюс новое. Никогда не теряй строки, которые уже были в файле.
  replace не сработал — перечитай файл и повтори.
- Перед write_file нового файла проверь по снимку, что такого файла нет; есть — дописывай, а не перезаписывай.
- Пиши всё по-русски.
- **Ответ владельцу — твоё последнее сообщение, после всех действий**: 1–4 строки обычного текста по формату из
  инструкций (✅/⚠️/❌ в начале), без Markdown, без рассуждений и без описания шагов. Ничего не пиши после ответа.
  Если инструкции требуют ответить «—» — ответь ровно «—».

"""

# Куда агенту нельзя писать (как deny в agent/settings.json для Claude); в «98 ⚙️ Настройки/Сценарии/» — можно.
PROTECTED = r'(\.assistant/|0 🕘 История/|98 ⚙️ Настройки/[^/"]*"|99 🔧 Служебное/(log|runs|usage|telegram)/|\.github/|\.obsidian/)'


def write_gemini(out: Path, instructions: str, servers: dict) -> None:
    """Настройки для Gemini CLI: кладутся в ~/.gemini/ на раннере (settings.json, GEMINI.md, policies/)."""
    (out / "policies").mkdir(parents=True, exist_ok=True)
    (out / "GEMINI.md").write_text(GEMINI_NOTE + instructions, encoding="utf-8")
    settings = {
        "mcpServers": servers,
        # Shell — только mv и mkdir (перенос заметок) и wait_prev.sh (дождаться предыдущей команды); Gemini сам проверяет, что команда не склеена с другими.
        "tools": {"core": ["read_file", "read_many_files", "write_file", "replace", "glob", "grep_search",
                           "list_directory", "google_web_search", "web_fetch",
                           "run_shell_command(mv)", "run_shell_command(mkdir)",
                           "run_shell_command(.assistant/scripts/wait_prev.sh)"]},
        "model": {"maxSessionTurns": 80},
        # Код ассистента (.assistant/) и .outbox/ — в .gitignore данных: без этого Gemini не читает сценарии.
        "context": {"fileFiltering": {"respectGitIgnore": False, "respectGeminiIgnore": False}},
        "security": {"auth": {"selectedType": "gemini-api-key"}, "folderTrust": {"enabled": False}},
        "privacy": {"usageStatisticsEnabled": False},
        "general": {"checkpointing": {"enabled": False}},
    }
    (out / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "policies" / "assistant.toml").write_text(
        "# Агенту нельзя менять код, настройки и журналы (как deny у Claude).\n"
        "[[rule]]\n"
        'toolName = ["write_file", "replace"]\n'
        f"argsPattern = '\"file_path\":\"[^\"]*{PROTECTED}'\n"
        'decision = "deny"\n'
        "priority = 900\n",
        encoding="utf-8",
    )


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    personal = DATA / SETTINGS
    addons = load_addons()
    on = enabled(addons, personal)

    # Личные сценарии: уточнения к дополнениям и свои.
    refine: dict[str, Path] = {}
    notes_refine: Path | None = None
    own: list[tuple[str, str, Path]] = []
    names = {key(a["title"]): i for i, a in addons.items()} | {key(i): i for i in addons}
    for f in sorted((personal / "Сценарии").glob("*.md")) if (personal / "Сценарии").is_dir() else []:
        meta, body = front_matter(f.read_text(encoding="utf-8"))
        if key(meta.get("выключено", "")) in ("да", "true", "yes"):
            continue
        if key(f.stem) == "заметки":  # уточнения к ядру: куда класть заметки
            notes_refine = f
            continue
        i = names.get(key(f.stem))
        if i:
            refine[i] = f
            continue
        h = re.search(r"^#\s+(.+)$", body, re.M)
        own.append((meta.get("intent") or (h.group(1) if h else f.stem), meta.get("examples", ""), f))

    rows = []
    for i in on:
        a = addons[i]
        files = f"`{rel(a['skill'])}`" + (f" + личное `{rel(refine[i])}`" if i in refine else "")
        for it in a.get("intents", []):
            rows.append(f"| {cell(it['intent'])} | {cell(it.get('examples', ''))} | {files} |")
    for intent, ex, f in own:
        rows.append(f"| {cell(intent)} | {cell(ex)} | `{rel(f)}` (личный сценарий) |")

    text = (CODE / "agent" / "instructions.md").read_text(encoding="utf-8")
    text = text.replace(MARK, "\n".join(rows)) if rows else text.replace(MARK + "\n", "")
    if notes_refine:
        t_notes = "`.assistant/agent/skills/notes.md`"
        text = text.replace(t_notes + " |", f"{t_notes} + личное `{rel(notes_refine)}` |", 1)
    titles = ", ".join(["«Заметки»"] + [f"«{addons[i]['title']}»" for i in on])
    text = text.replace("\n## Формат ответа", f"\nНазвания дополнений (для личных уточнений в `{SETTINGS}/Сценарии/<Название>.md`): {titles}.\n\n## Формат ответа", 1)
    repo = os.environ.get("DATA_REPO") or os.environ.get("GITHUB_REPOSITORY") or "OWNER/DATA"
    text = text.replace("{DATA_URL}", f"https://github.com/{repo}/blob/main")
    off = [a for i, a in addons.items() if i not in on]
    if off:
        names_off = ", ".join(f"«{a['title']}» ({a['description'].split('.')[0].lower()})" for a in off)
        text += (f"\n\n## Выключенные дополнения\n\nУ владельца выключены: {names_off}. Если команда про это — не ищи их "
                 f"сценарии: сохрани текст заметкой в `1 📥 Входящие/` и ответь `⚠️`, что это можно включить галочкой "
                 f"в `{SETTINGS}/Дополнения.md` (что подключить — в каталоге возможностей).\n")
    rules = personal / "Правила.md"
    if rules.exists():
        _, body = front_matter(rules.read_text(encoding="utf-8"))
        body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
        body = re.sub(r"^#\s+.*(\n|$)", "", body.strip(), count=1).strip()
        if body:
            text += f"\n\n## Личные правила владельца (`{SETTINGS}/Правила.md`, приоритетнее общих)\n\n{body}\n"
    (out / "instructions.md").write_text(text, encoding="utf-8")

    servers: dict = {}
    for i in on:
        servers.update(addons[i].get("mcp", {}))
    pm = personal / "mcp.json"
    if pm.exists():
        try:
            servers.update(json.loads(pm.read_text(encoding="utf-8")).get("mcpServers", {}))
        except json.JSONDecodeError as e:
            print(f"::warning::{SETTINGS}/mcp.json: ошибка JSON ({e}), свои MCP не подключены", file=sys.stderr)
    (out / "mcp.json").write_text(json.dumps({"mcpServers": servers}, ensure_ascii=False, indent=2), encoding="utf-8")

    # Имена ключей (${ИМЯ}) из env/args MCP-серверов — workflow передаст агенту только их.
    names = sorted(set(re.findall(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", json.dumps(servers))))
    (out / "env.txt").write_text("\n".join(names) + ("\n" if names else ""), encoding="utf-8")

    settings = json.loads((CODE / "agent" / "settings.json").read_text(encoding="utf-8"))
    settings["permissions"]["allow"] += [f"mcp__{s}" for s in servers if f"mcp__{s}" not in settings["permissions"]["allow"]]
    (out / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")

    write_gemini(out / "gemini", text, servers)

    print("Дополнения:", ", ".join(on) or "—")
    if refine or own:
        print("Личные сценарии:", ", ".join([f.stem for f in refine.values()] + [f.stem for _, _, f in own]))


if __name__ == "__main__":
    main()
