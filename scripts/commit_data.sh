#!/usr/bin/env bash
# Закоммитить и запушить изменения в репозитории данных (текущая папка). Несколько запусков подряд
# могут идти параллельно → rebase и повтор.  Использование: commit_data.sh "сообщение коммита"
set -uo pipefail
git config user.name  "assistant-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
# Журнал, история, сообщения и расход дописываются каждым запуском: при параллельных командах их правки сходятся
# в одних и тех же строках, и rebase падал с конфликтом. Для этих файлов — слияние «оставить обе стороны».
mkdir -p .git/info
cat > .git/info/attributes <<'ATTR'
99*/log/*.md merge=union
99*/usage/*.csv merge=union
99*/telegram/*.md merge=union
0*/История.md merge=union
ATTR
# Вложения команды (.inbox/) не храним: в заметки попадает только то, что агент перенёс туда сам.
rm -rf .inbox
git add -A
if git diff --cached --quiet; then echo "Нет изменений"; exit 0; fi
git commit -q -m "${1:-assistant}"
for i in 1 2 3 4 5 6; do
  if git pull -q --rebase origin main; then
    git push -q origin HEAD:main && exit 0
  else
    echo "Конфликт при rebase (попытка $i): $(git diff --name-only --diff-filter=U | tr '\n' ' ')"
    git rebase --abort 2>/dev/null
  fi
  sleep $((i * 3))
done
echo "::error::Не удалось запушить изменения"; exit 1
