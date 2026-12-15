#!/usr/bin/env bash
# Проверить команду на изменённом коде, как в CI, но без последствий: копия данных во временной папке, этот код —
# её .assistant/, настоящий агент (run_agent.sh). Telegram и Todoist не трогаются (сообщения остаются в .outbox).
# Использование (из папки кода): DATA_DIR=<клон данных> scripts/try_command.sh "текст команды"
# Нужен CLAUDE_CODE_OAUTH_TOKEN (или вход claude). Печатает ответ агента, изменённые файлы и расход.
set -euo pipefail
CODE="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${DATA_DIR:?Укажи DATA_DIR — папку данных}"
TEXT="${1:?Укажи текст команды}"
T="$(mktemp -d)"; mkdir -p "$T/work" "$T/tmp"
tar -C "$DATA" --exclude=./.git --exclude=./.assistant -cf - . | tar -C "$T/work" -xf -
tar -C "$CODE" --exclude=./.git -cf - . | (mkdir -p "$T/work/.assistant" && tar -C "$T/work/.assistant" -xf -)
cd "$T/work"
git init -q . && git add -A && git -c user.name=t -c user.email=t@t commit -qm base
RUNNER_TEMP="$T/tmp" CMD_TEXT="$TEXT" SECRETS_JSON='{}' .assistant/scripts/run_agent.sh || echo "(агент завершился с ошибкой)"
echo "--- ответ ---"; cat "$T/tmp/reply.txt" 2>/dev/null || true
echo "--- изменённые файлы ---"; git status --short -- . ':!.assistant'
[ -f .outbox/telegram.json ] && { echo "--- ушло бы в Telegram ---"; cat .outbox/telegram.json; }
echo "--- расход ---"; jq -c '{num_turns, total_cost_usd, duration_ms}' "$T/tmp/claude.json" 2>/dev/null || true
echo "Папка прогона: $T"
