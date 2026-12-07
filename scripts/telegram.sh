#!/usr/bin/env bash
# Отправить сообщение владельцу через Telegram Bot API.
# Использование: scripts/telegram.sh "текст"   или   echo "текст" | scripts/telegram.sh
# Нужны переменные окружения TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID.
set -euo pipefail

TEXT="${1:-$(cat)}"
if [ -z "${TELEGRAM_BOT_TOKEN:-}" ] || [ -z "${TELEGRAM_CHAT_ID:-}" ]; then
  echo "telegram.sh: TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID не заданы, сообщение не отправлено:" >&2
  echo "$TEXT" >&2
  exit 0
fi

# Лимит Telegram — 4096 символов.
if [ "${#TEXT}" -gt 4000 ]; then TEXT="${TEXT:0:4000}…"; fi

curl -fsS -o /dev/null "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
  --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
  --data-urlencode "text=${TEXT}" \
  --data-urlencode "disable_web_page_preview=true"
