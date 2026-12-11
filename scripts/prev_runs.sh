#!/usr/bin/env bash
# Команды, надиктованные подряд, выполняются параллельно. Если сейчас ещё идёт более ранний запуск этого
# workflow, отмечаем это для агента ($RUNNER_TEMP/prev_running) и в фоне ждём его конца ($RUNNER_TEMP/prev_done).
# Сам запуск не ждёт: агент вызовет scripts/wait_prev.sh, только если команда опирается на предыдущую
# («отправь Алике то же, что Диасу»). Нужен GH_TOKEN с правом actions: read (permissions в workflow данных);
# без него ничего не отмечаем — как раньше.  Окружение: GH_TOKEN, REPO (owner/name), RUN_ID, RUNNER_TEMP.
set -uo pipefail
WAIT_MAX="${WAIT_MAX:-180}"

running() {  # сколько более ранних запусков этого workflow ещё не закончились
  gh api "repos/$REPO/actions/workflows/$WF/runs?per_page=30" \
    --jq "[.workflow_runs[] | select(.id < $RUN_ID and .status != \"completed\")] | length" 2>/dev/null || echo 0
}

if [ "${1:-}" = "--watch" ]; then  # фон: ждём конца более ранних запусков
  WF="$2"; waited=0
  while [ "$waited" -lt "$WAIT_MAX" ] && [ "$(running)" != 0 ]; do sleep 5; waited=$((waited + 5)); done
  touch "$RUNNER_TEMP/prev_done"; exit 0
fi

WF="$(gh api "repos/$REPO/actions/runs/$RUN_ID" --jq .workflow_id 2>/dev/null)" || {
  echo "Нет доступа к списку запусков (в workflow данных нет permissions: actions: read)"; exit 0; }
n="$(running)"
[ "${n:-0}" = 0 ] && { echo "Более ранних команд в работе нет"; exit 0; }
echo "Ещё выполняются более ранние команды: $n — агент подождёт их, только если команда от них зависит"
echo "$n" > "$RUNNER_TEMP/prev_running"
nohup "$0" --watch "$WF" >/dev/null 2>&1 &
exit 0
