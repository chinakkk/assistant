#!/usr/bin/env bash
# Для агента: дождаться более ранних команд, которые ещё выполняются (см. prev_runs.sh), и подтянуть их
# результат — журнал, заметки, отправленные сообщения. Затем печатает свежие «Предыдущие команды».
# Запускать из корня репозитория данных: .assistant/scripts/wait_prev.sh
set -uo pipefail
T="${RUNNER_TEMP:-/tmp}"
[ -f "$T/prev_running" ] || { echo "Более ранних команд в работе нет — ждать нечего"; exit 0; }
waited=0
while [ ! -f "$T/prev_done" ] && [ "$waited" -lt 110 ]; do sleep 2; waited=$((waited + 2)); done
[ -f "$T/prev_done" ] || echo "Предыдущая команда всё ещё выполняется — дальше не ждём"
# Свежие данные; свои несохранённые правки (если есть) остаются.
if git fetch -q --depth=1 origin main 2>/dev/null && git reset -q --keep FETCH_HEAD 2>/dev/null; then
  echo "Данные обновлены (ждали $waited с). Свежие команды:"
  python3 .assistant/scripts/recent.py 3 2>/dev/null || true
else
  echo "Не удалось подтянуть свежие данные"
fi
rm -f "$T/prev_running"
