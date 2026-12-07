#!/usr/bin/env python3
"""Переводит журнал Gemini CLI (--output-format stream-json) в формат Claude Code stream-json,
чтобы ответ, расшифровка прогона и расход (run_record.py) работали одинаково для обоих движков.

Использование: gemini_stream.py gemini.jsonl [stderr.txt] > claude.jsonl
"""
import json
import re
import sys

# Инструменты Gemini → имена, как у Claude (сценарии и run_record.py ориентируются на них).
NAMES = {
    "read_file": "Read", "read_many_files": "Read", "write_file": "Write", "replace": "Edit",
    "glob": "Glob", "grep_search": "Grep", "search_file_content": "Grep", "list_directory": "LS",
    "google_web_search": "WebSearch", "web_fetch": "WebFetch",
}


def why(err_path: str | None) -> str:
    """Последняя осмысленная строка stderr — причина, если Gemini упал без итога."""
    try:
        lines = [re.sub(r"\x1b\[[0-9;]*m", "", s).strip() for s in open(err_path, encoding="utf-8", errors="replace")]
    except (OSError, TypeError):
        return ""
    lines = [s for s in lines if s and "256-color" not in s and not s.startswith("at ")]
    msg = next((s for s in reversed(lines) if "authoriz" in s.lower() or "error" in s.lower()), lines[-1] if lines else "")
    if "Manual authorization is required" in msg:
        return "Gemini: вход в аккаунт Google устарел — заново войди на компьютере и обнови секрет GEMINI_OAUTH_CREDS"
    return f"Gemini: {msg[:300]}" if msg else ""


def main(path: str, err_path: str | None = None) -> None:
    out = []
    text, last_text, turns, model = [], "", 0, ""
    n = 0

    any_text = ""  # последний непустой текст: если Gemini ответил до последнего действия, ответ не теряется

    def flush() -> None:
        nonlocal text, last_text, n, any_text
        s = "".join(text)
        if s.strip():
            n += 1
            out.append({"type": "assistant", "message": {"id": f"g{n}", "content": [{"type": "text", "text": s}]}})
            any_text = s
        last_text = s
        text = []

    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = e.get("type")
        if t == "init":
            model = e.get("model", "")
            out.append({"type": "system", "subtype": "init", "model": model, "session_id": e.get("session_id")})
        elif t == "message" and e.get("role") == "assistant":
            text.append(e.get("content") or "")
        elif t == "tool_use":
            flush()
            turns += 1
            n += 1
            inp = dict(e.get("parameters") or {})
            if "absolute_path" in inp and "file_path" not in inp:
                inp["file_path"] = inp["absolute_path"]
            name = e.get("tool_name", "?")
            out.append({"type": "assistant", "message": {"id": f"g{n}", "content": [
                {"type": "tool_use", "id": e.get("tool_id"), "name": NAMES.get(name, name), "input": inp}]}})
        elif t == "tool_result":
            err = e.get("status") == "error"
            content = (e.get("error") or {}).get("message", "") if err else (e.get("output") or "")
            out.append({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": e.get("tool_id"), "is_error": err, "content": str(content)}]}})
        elif t == "result":
            flush()
            stats = e.get("stats") or {}
            usage = {}
            for m, s in (stats.get("models") or {}).items():
                cached = s.get("cached", 0) or 0
                usage[m] = {"inputTokens": max((s.get("input_tokens", 0) or 0) - cached, 0),
                            "cacheReadInputTokens": cached, "outputTokens": s.get("output_tokens", 0) or 0}
            ok = e.get("status") == "success"
            out.append({
                "type": "result", "subtype": "success" if ok else "error", "is_error": not ok,
                "result": (last_text.strip() or any_text.strip()) if ok else (e.get("error") or {}).get("message", "Ошибка Gemini"),
                "num_turns": turns + 1, "duration_ms": stats.get("duration_ms", 0), "total_cost_usd": 0,
                "modelUsage": usage,
            })
    if not out or out[-1].get("type") != "result":  # упал без итога
        flush()
        out.append({"type": "result", "subtype": "error", "is_error": True, "result": why(err_path) or "Gemini завершился без ответа",
                    "num_turns": turns + 1, "duration_ms": 0, "total_cost_usd": 0, "modelUsage": {}})
    for o in out:
        print(json.dumps(o, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
