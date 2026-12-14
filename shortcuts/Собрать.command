#!/bin/bash
# Двойной клик в Finder: забрать свежий код, собрать Быстрые команды с вашими ключами из secrets.json,
# подписать и открыть — останется нажать «Заменить». Подробности — README.md рядом.
cd "$(dirname "$0")" || exit 1

echo "→ Забираю свежий код…"
git pull --ff-only || echo "⚠️  Не получилось обновить код — собираю то, что есть."

if [ ! -f secrets.json ]; then
  echo "❌ Рядом нет secrets.json с ключами — см. README.md, раздел «Первая настройка»."
  exit 1
fi

rm -rf out && mkdir -p out/signed
python3 build.py out || { echo "❌ Сборка не удалась (текст ошибки выше)."; exit 1; }
python3 validate.py out/*.shortcut || { echo "❌ Проверка не прошла (текст выше)."; rm -f out/*.shortcut; exit 1; }

for f in out/*.shortcut; do
  name=$(basename "$f")
  shortcuts sign -m anyone -i "$f" -o "out/signed/$name" 2>&1 | grep -v "Unrecognized attribute"
  if [ ! -s "out/signed/$name" ]; then
    echo "❌ Не подписалась «$name». Проверьте, что на Mac выполнен вход в iCloud."
    rm -f out/*.shortcut
    exit 1
  fi
done
rm -f out/*.shortcut  # неподписанные копии с ключами не храним

open out/signed/*.shortcut
echo "✅ Готово (v$(cat version.txt)): в открывшихся окнах нажмите «Заменить» (новая команда — «Добавить»)."
