#!/usr/bin/env python3
"""Сохранить прогон ассистента: читаемую расшифровку и строку расхода токенов.

  python3 scripts/run_record.py STREAM.jsonl REPLY.txt

Пишет:
  runs/YYYY-MM/YYYY-MM-DD_HHMM_<run>.md — команда, шаги агента (текст, инструменты, результаты), итоговый ответ, токены;
  usage/YYYY-MM.csv                       — одна строка на прогон (сводка: scripts/usage.py).

Окружение: CMD_TEXT, RUN_URL, GITHUB_RUN_ID, GITHUB_EVENT_NAME, CLAUDE_OUTCOME и значения секретов
в SCRUB_* — они вырезаются из расшифровки.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# Куда писать runs/ и usage/: репозиторий данных (в CI — текущая папка).
ROOT = Path(os.environ.get("DATA_DIR") or Path.cwd()) / "99 🔧 Служебное"
TOOL_INPUT_MAX = 600
TOOL_RESULT_MAX = 1200
TEXT_MAX = 6000

CSV_FIELDS = [
    "datetime", "run_id", "event", "command", "skills", "tools", "turns", "duration_s", "models",
    "input_tokens", "cache_write_tokens", "cache_read_tokens", "output_tokens", "total_tokens",
    "web_searches", "cost_usd", "status",
]


def secrets() -> list[str]:
    vals = [v for k, v in os.environ.items() if k.startswith("SCRUB_") and k != "SCRUB_JSON"]
    try:  # SCRUB_JSON — toJSON(secrets): все секреты репозитория
        for v in json.loads(os.environ.get("SCRUB_JSON") or "{}").values():
            if not isinstance(v, str):
                continue
            vals.append(v)
            try:  # секрет-JSON (например, вход Gemini) — вырезать и значения внутри
                inner = json.loads(v)
                if isinstance(inner, dict):
                    vals += [x for x in inner.values() if isinstance(x, str)]
            except ValueError:
                pass
    except ValueError:
        pass
    return sorted({v for v in vals if len(v) >= 8}, key=len, reverse=True)


SECRETS = secrets()


def scrub(s: str) -> str:
    for v in SECRETS:
        s = s.replace(v, "«секрет»")
    return s


def cut(s: str, n: int) -> str:
    s = scrub(s)
    return s if len(s) <= n else s[:n] + f"\n… (обрезано, всего {len(s)} символов)"


def sp(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def fence(s: str) -> str:
    s = s.replace("```", "ʼʼʼ")
    return f"```\n{s}\n```"


def result_text(content) -> str:
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if b.get("type") == "text":
            parts.append(b.get("text", ""))
        else:
            parts.append(f"[{b.get('type')}]")
    return "\n".join(parts)


def parse(path: Path):
    init, result, steps = None, None, []
    skills, tools, seen = [], {}, set()
    if not path.exists():
        return init, result, steps, skills, tools
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = e.get("type")
        if t == "system" and e.get("subtype") == "init":
            init = e
        elif t == "result":
            result = e
        elif t == "assistant":
            msg = e.get("message", {})
            for b in msg.get("content", []):
                key = (msg.get("id"), b.get("id") or b.get("text", "")[:50])
                if key in seen:
                    continue
                seen.add(key)
                if b.get("type") == "text" and b.get("text", "").strip():
                    steps.append(("text", b["text"]))
                elif b.get("type") == "tool_use":
                    name, inp = b.get("name", "?"), b.get("input", {})
                    tools[name] = tools.get(name, 0) + 1
                    if name == "Skill" and inp.get("skill"):
                        skills.append(inp["skill"])
                    path = str(inp.get("file_path", ""))
                    # Сценарий = прочитанный файл: agent/skills/<имя>.md, addons/<имя>/skill.md или личный «Сценарии/<имя>.md».
                    if name == "Read" and "agent/skills/" in path:
                        skills.append(Path(path).stem)
                    elif name == "Read" and "/addons/" in path and path.endswith("/skill.md"):
                        skills.append(Path(path).parent.name)
                    elif name == "Read" and "Настройки/Сценарии/" in path:
                        skills.append("личное:" + Path(path).stem)
                    steps.append(("tool", name, json.dumps(inp, ensure_ascii=False, indent=1)))
        elif t == "user" and not e.get("isSynthetic"):
            content = e.get("message", {}).get("content")
            if isinstance(content, list):
                for b in content:
                    if b.get("type") == "tool_result":
                        steps.append(("result", bool(b.get("is_error")), result_text(b.get("content"))))
    return init, result, steps, skills, tools


def usage_numbers(result) -> dict:
    n = dict(input_tokens=0, cache_write_tokens=0, cache_read_tokens=0, output_tokens=0, web_searches=0)
    models = []
    for model, u in ((result or {}).get("modelUsage") or {}).items():
        models.append(model.replace("claude-", ""))
        n["input_tokens"] += u.get("inputTokens", 0)
        n["cache_write_tokens"] += u.get("cacheCreationInputTokens", 0)
        n["cache_read_tokens"] += u.get("cacheReadInputTokens", 0)
        n["output_tokens"] += u.get("outputTokens", 0)
        n["web_searches"] += u.get("webSearchRequests", 0)
    if not models and result and result.get("usage"):  # старый формат без modelUsage
        u = result["usage"]
        n.update(input_tokens=u.get("input_tokens", 0), cache_write_tokens=u.get("cache_creation_input_tokens", 0),
                 cache_read_tokens=u.get("cache_read_input_tokens", 0), output_tokens=u.get("output_tokens", 0))
    n["total_tokens"] = sum(n[k] for k in ("input_tokens", "cache_write_tokens", "cache_read_tokens", "output_tokens"))
    n["models"] = "+".join(models)
    return n


def main() -> None:
    stream, reply_path = Path(sys.argv[1]), Path(sys.argv[2])
    now = datetime.now()
    run_id = os.environ.get("GITHUB_RUN_ID", "local")
    command = os.environ.get("CMD_TEXT", "").strip()
    reply = reply_path.read_text(encoding="utf-8") if reply_path.exists() else ""
    init, result, steps, skills, tools = parse(stream)
    u = usage_numbers(result)
    outcome = os.environ.get("CLAUDE_OUTCOME", "")
    status = "error" if (outcome and outcome != "success") or not result or result.get("is_error") else "ok"
    turns = (result or {}).get("num_turns", "")
    duration = round((result or {}).get("duration_ms", 0) / 1000, 1)
    cost = round((result or {}).get("total_cost_usd", 0) or 0, 4)

    # ── Расшифровка ──
    md = [
        f"# {now:%Y-%m-%d %H:%M} — {cut(command, 120) or '(пусто)'}",
        "",
        f"- Статус: **{status}**, событие: {os.environ.get('GITHUB_EVENT_NAME', 'local')}, лог: {os.environ.get('RUN_URL', '—')}",
        f"- Модель: {u['models'] or (init or {}).get('model', '—')}, шагов: {turns}, время: {duration} с",
        f"- Токены: всего {sp(u['total_tokens'])} — ввод {sp(u['input_tokens'])}, запись в кэш {sp(u['cache_write_tokens'])}, "
        f"чтение кэша {sp(u['cache_read_tokens'])}, вывод {sp(u['output_tokens'])}; поисков: {u['web_searches']}; "
        f"эквивалент API: ${cost}",
        f"- Скиллы: {', '.join(skills) or '—'}; инструменты: "
        + (", ".join(f"{k}×{v}" for k, v in tools.items()) or "—"),
        "",
        "## Команда",
        "",
        fence(cut(command, TEXT_MAX)),
        "",
        "## Ход работы",
        "",
    ]
    for s in steps:
        if s[0] == "text":
            md += [f"**Claude:** {cut(s[1], TEXT_MAX)}", ""]
        elif s[0] == "tool":
            md += [f"🔧 **{s[1]}**", fence(cut(s[2], TOOL_INPUT_MAX)), ""]
        else:
            md += [("❗ ошибка инструмента" if s[1] else "↳ результат"), fence(cut(s[2], TOOL_RESULT_MAX)), ""]
    if not steps:
        md += ["(шагов нет — агент не запустился или упал сразу)", ""]
    md += ["## Ответ в Telegram", "", fence(cut(reply, TEXT_MAX) or "(пусто)"), ""]

    runs_dir = ROOT / "runs" / f"{now:%Y-%m}"
    runs_dir.mkdir(parents=True, exist_ok=True)
    (runs_dir / f"{now:%Y-%m-%d_%H%M}_{run_id}.md").write_text("\n".join(md), encoding="utf-8")

    # ── Строка расхода ──
    usage_file = ROOT / "usage" / f"{now:%Y-%m}.csv"
    usage_file.parent.mkdir(parents=True, exist_ok=True)
    new = not usage_file.exists()
    with usage_file.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if new:
            w.writeheader()
        w.writerow({
            "datetime": f"{now:%Y-%m-%d %H:%M}", "run_id": run_id,
            "event": os.environ.get("GITHUB_EVENT_NAME", "local"),
            "command": scrub(" ".join(command.split()))[:200], "skills": "+".join(skills),
            "tools": " ".join(f"{k}:{v}" for k, v in tools.items()), "turns": turns, "duration_s": duration,
            "cost_usd": cost, "status": status,
            **{k: u[k] for k in ("models", "input_tokens", "cache_write_tokens", "cache_read_tokens",
                                 "output_tokens", "total_tokens", "web_searches")},
        })
    print(f"run_record: {status}, {u['total_tokens']} токенов, ${cost}")


if __name__ == "__main__":
    main()
