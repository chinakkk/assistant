#!/usr/bin/env bash
# Выполнить одну команду агентом. Запускать из корня репозитория данных (код — в .assistant/).
# Окружение: CMD_TEXT, BACKGROUND, RUNNER_TEMP, SECRETS_JSON (toJSON(secrets)),
#            AI_ENGINE=claude|gemini (по умолчанию claude), CLAUDE_MODEL / GEMINI_MODEL — переопределить модель.
# Итог: $RUNNER_TEMP/claude.jsonl (журнал в формате Claude), claude.json (итог), reply.txt (ответ владельцу).
set -uo pipefail
ENGINE="${AI_ENGINE:-claude}"
AGENT_DIR="$RUNNER_TEMP/agent"
python3 .assistant/scripts/build_agent.py "$AGENT_DIR" || exit 1

SJ="${SECRETS_JSON:-}"; [ -n "$SJ" ] || SJ='{}'   # не экспортируется: агенту не виден
secret() { jq -r --arg n "$1" '.[$n] // empty' <<<"$SJ"; }
# Агенту — только ключи его MCP-серверов (${ИМЯ} в mcp.json) и ключ движка; остальные секреты ему недоступны.
for name in $(cat "$AGENT_DIR/env.txt"); do export "$name=$(secret "$name")"; done

# Тяжёлое (развёрнутая статья) — сильная модель; остальное — быстрая: её хватает с запасом.
HEAVY=""; printf '%s' "$CMD_TEXT" | grep -qiE 'развёрнут|развернут|подробн|глубок' && HEAVY=1

PROMPT="Команда (надиктована голосом, возможны ошибки распознавания). Текущее время: $(date '+%Y-%m-%d %H:%M %Z, %A').

$(.assistant/scripts/agent_context.sh || true)

Команда: $CMD_TEXT"
if [ -n "${BACKGROUND:-}" ]; then
  PROMPT="$PROMPT

Это фоновая задача по расписанию, а не новая команда: выполни её (новых фоновых задач не ставь).
Если сообщать владельцу нечего — ответь ровно одним символом «—»."
fi

case "$ENGINE" in
  claude)
    export CLAUDE_CODE_OAUTH_TOKEN="${CLAUDE_CODE_OAUTH_TOKEN:-$(secret CLAUDE_CODE_OAUTH_TOKEN)}"
    unset SECRETS_JSON
    TOOLS="Bash,Read,Write,Edit,Glob,Grep,WebSearch,WebFetch"
    if [ -n "$HEAVY" ]; then MODEL="opus"; TOOLS="$TOOLS,Agent"; else MODEL="sonnet"; fi
    [ -n "${CLAUDE_MODEL:-}" ] && MODEL="$CLAUDE_MODEL"
    echo "Движок: Claude, модель: $MODEL"
    # --disable-slash-commands: без встроенных скиллов Claude Code (~4 тыс. токенов на каждом шаге).
    # --exclude-dynamic-system-prompt-sections: системный промпт одинаковый у всех запусков → кэш переиспользуется.
    # --settings обязателен: на чистом раннере воркспейс «не доверен», без флага разрешения не загружаются.
    claude -p "$PROMPT" \
      --model "$MODEL" \
      --append-system-prompt-file "$AGENT_DIR/instructions.md" \
      --disable-slash-commands \
      --exclude-dynamic-system-prompt-sections \
      --tools "$TOOLS" \
      --max-turns 40 \
      --output-format stream-json --verbose \
      --permission-mode dontAsk \
      --settings "$AGENT_DIR/settings.json" \
      --mcp-config "$AGENT_DIR/mcp.json" \
      > "$RUNNER_TEMP/claude.jsonl"
    ;;
  gemini)
    export GEMINI_API_KEY="${GEMINI_API_KEY:-$(secret GEMINI_API_KEY)}"
    unset SECRETS_JSON
    GHOME="${GEMINI_HOME:-$HOME}/.gemini"
    mkdir -p "$GHOME" && cp -r "$AGENT_DIR/gemini/." "$GHOME/"
    MODEL_ARGS=()
    MODEL="${GEMINI_MODEL:-}"
    [ -z "$MODEL" ] && [ -n "$HEAVY" ] && MODEL="${GEMINI_HEAVY_MODEL:-}"
    [ -n "$MODEL" ] && MODEL_ARGS=(--model "$MODEL")
    echo "Движок: Gemini, модель: ${MODEL:-по умолчанию}"
    gemini -p "$PROMPT" "${MODEL_ARGS[@]}" \
      --approval-mode yolo \
      --skip-trust \
      --output-format stream-json \
      > "$RUNNER_TEMP/gemini.jsonl"
    python3 .assistant/scripts/gemini_stream.py "$RUNNER_TEMP/gemini.jsonl" > "$RUNNER_TEMP/claude.jsonl"
    ;;
  *) echo "::error::AI_ENGINE=$ENGINE: поддерживаются claude и gemini"; exit 1 ;;
esac

jq -c -R 'fromjson? | select(.type == "result")' "$RUNNER_TEMP/claude.jsonl" | tail -n 1 > "$RUNNER_TEMP/claude.json"
jq -r '.result // empty' "$RUNNER_TEMP/claude.json" > "$RUNNER_TEMP/reply.txt"
python3 .assistant/scripts/fix_links.py "$RUNNER_TEMP/reply.txt" || true
jq -c '{is_error, subtype, num_turns, duration_ms}' "$RUNNER_TEMP/claude.json"
[ "$(jq -r '.is_error' "$RUNNER_TEMP/claude.json")" = "true" ] && exit 1
exit 0
