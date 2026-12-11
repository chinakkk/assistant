#!/usr/bin/env bash
# Снимок репозитория данных для промпта агента — чтобы не тратить шаги на ls.
# Папки заметок в корне (до 2 уровней, кроме подпапок закладок), имена заметок, люди с прозвищами, категории закладок,
# дневник сна (число ночей и последние).
set -uo pipefail
cd "${DATA_DIR:-.}" || exit 0
SVC="99 🔧 Служебное"
SET="98 ⚙️ Настройки"
PEOPLE="2 👤 Люди"
BOOK="4 🔖 Закладки"
SLEEP="6 😴 Сон"   # дневник сна: по заметке на ночь — в снимке только число и последние

# Папки заметок: всё в корне, кроме скрытых и служебной.
dirs() { find . -mindepth 1 -maxdepth 1 -type d ! -name '.*' ! -name "$SVC" ! -name "$SET" -printf '%f\n' | sort; }
[ -n "$(dirs)" ] || exit 0

echo "Папки заметок:"
dirs | while IFS= read -r d; do
  echo "- $d"
  [ "$d" = "$BOOK" ] && continue
  find "$d" -mindepth 1 -maxdepth 1 -type d ! -name '.*' -printf '%f\n' | sort | sed "s|^|- $d/|"
done | head -60

echo "Заметки (кроме людей и закладок):"
dirs | grep -vxF -e "$PEOPLE" -e "$BOOK" -e "$SLEEP" | while IFS= read -r d; do
  find "$d" -type f -name '*.md' ! -path '*/.*'
done | sed 's|\.md$||' | sort | head -300 | sed 's/^/- /'

if [ -d "$PEOPLE" ]; then
  echo "Люди ($PEOPLE):"
  for f in "$PEOPLE"/*.md; do
    [ -e "$f" ] || continue
    name="$(basename "$f" .md)"
    aliases="$(sed -n '1,12{s/^aliases: *\[\(.*\)\]/\1/p}' "$f" | head -1)"
    if [ -n "$aliases" ]; then echo "- $name ($aliases)"; else echo "- $name"; fi
  done | head -100
fi

if [ -d "$BOOK" ]; then
  echo "Категории закладок ($BOOK):"
  for d in "$BOOK"/*/; do
    [ -d "$d" ] || continue
    echo "- $(basename "$d"): $(find "$d" -maxdepth 1 -name '*.md' | wc -l)"
  done
fi

if [ -d "$SLEEP" ]; then
  n="$(find "$SLEEP" -maxdepth 1 -name '*.md' | wc -l)"
  last="$(find "$SLEEP" -maxdepth 1 -name '*.md' -printf '%f\n' | sed 's|\.md$||' | sort | tail -3 | paste -sd ',' | sed 's/,/, /g')"
  echo "Сон ($SLEEP): $n заметок${last:+, последние: $last}"
fi
