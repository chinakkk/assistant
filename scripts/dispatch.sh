#!/usr/bin/env bash
# Отправить команду агенту с компьютера (то же, что делает Быстрая команда на iPhone).
# Использование: GITHUB_PAT=... scripts/dispatch.sh "Создай заметку про ..."
#   или, если установлен и авторизован gh: scripts/dispatch.sh "..."
set -euo pipefail
REPO="${ASSISTANT_REPO:-chinakkk/assistant}"
TEXT="${1:?Укажи текст команды}"
BODY="$(jq -n --arg t "$TEXT" '{event_type:"cmd", client_payload:{text:$t}}')"

if [ -n "${GITHUB_PAT:-}" ]; then
  curl -fsS -X POST "https://api.github.com/repos/${REPO}/dispatches" \
    -H "Authorization: Bearer ${GITHUB_PAT}" \
    -H "Accept: application/vnd.github+json" \
    -d "$BODY"
else
  echo "$BODY" | gh api "repos/${REPO}/dispatches" --input -
fi
echo "Отправлено: $TEXT"
