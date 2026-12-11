#!/usr/bin/env bash
# Команды, надиктованные подряд, выполняются параллельно: следующая («отправь Алике то же, что Диасу») стартует,
# пока предыдущая ещё не записала журнал и сообщения. Ждём, пока закончатся более ранние запуски этого же
# workflow (не дольше WAIT_MAX секунд), и берём свежие данные. Нужен GH_TOKEN с правом actions: read
# (в workflow данных — permissions: actions: read); без него не ждём — как раньше.
# Окружение: GH_TOKEN, REPO (owner/name), RUN_ID.  Запускать из корня репозитория данных.
set -uo pipefail
WAIT_MAX="${WAIT_MAX:-150}"
WF="$(gh api "repos/$REPO/actions/runs/$RUN_ID" --jq .workflow_id 2>/dev/null)" || {
  echo "Нет доступа к списку запусков (в workflow данных нет permissions: actions: read) — не ждём"; exit 0; }
QUERY="[.workflow_runs[] | select(.id < $RUN_ID and .status != \"completed\")] | length"
waited=0
while :; do
  n="$(gh api "repos/$REPO/actions/workflows/$WF/runs?per_page=30" --jq "$QUERY" 2>/dev/null)" || break
  [ "${n:-0}" = 0 ] && break
  [ "$waited" -ge "$WAIT_MAX" ] && { echo "::warning::Предыдущая команда всё ещё выполняется — не ждём дольше"; break; }
  echo "Ждём предыдущую команду (выполняется: $n)…"
  sleep 5; waited=$((waited + 5))
done
if [ "$waited" -gt 0 ]; then
  # Свежие данные: журнал, история и заметки предыдущей команды. Рабочая папка ещё чистая.
  git fetch -q --depth=1 origin main && git reset -q --hard FETCH_HEAD && echo "Данные обновлены после ожидания ($waited с)"
fi
exit 0
