#!/usr/bin/env bash
# Закоммитить и запушить изменения в репозитории данных (текущая папка). Несколько запусков подряд
# могут идти параллельно → rebase и повтор.  Использование: commit_data.sh "сообщение коммита"
set -uo pipefail
git config user.name  "assistant-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -A
if git diff --cached --quiet; then echo "Нет изменений"; exit 0; fi
git commit -q -m "${1:-assistant}"
for i in 1 2 3 4 5; do
  git pull -q --rebase origin main && git push -q origin HEAD:main && exit 0
  sleep $((i * 3))
done
echo "::error::Не удалось запушить изменения"; exit 1
