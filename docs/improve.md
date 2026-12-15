# Доработка ассистента голосом («Клод, …»)

Только для владельца кода (того, у кого есть право записи в репозиторий `assistant`). Скажи:
«Клод, сделай так, чтобы по фразе „такси домой“ …» — ассистент сам допишет свой код.

1. Обычная команда видит в начале «Клод» (или «Claude», «Доработай ассистента») и пересылает просьбу
   в workflow данных `improve.yml`; бот отвечает «Принял». С «Поделиться» и в фоновых задачах не срабатывает.
2. Claude (Opus) читает код и присылает план: как понял, что сделает, вопросы с вариантами по умолчанию.
   Под планом — кнопки **✅ Делай**, **✏️ Дополнить**, **❌ Отмена**. Дополнить можно и просто текстом в чат
   с ботом (или ответом на план) — план пересоберётся. Ждёт 30 минут, потом ничего не делает.
3. «Делай» — та же сессия Claude пишет код, описывает возможность в `docs/capabilities.md`, проверяет
   (`scripts/try_command.sh`) и делает коммит. Скрипт пушит ветку, открывает PR с меткой «голосом» и сразу мёржит.
   Личные правки (свои сценарии, правила) — в `98 ⚙️ Настройки/` данных, не в код.
4. Итог — сообщением бота и записью в `7 🤖 Ассистент/Доработки голосом.md` (номер, команда, PR, «Проверено: нет»).
   Перепроверить: в чате Claude Code «перепроверь доработки голосом».

Логика — `scripts/improve.py`, `actions/improve/`; перехват фразы — шаг «Доработка ассистента?» в `actions/run`.

## Подключение (один раз)

1. **Токен.** GitHub → Settings → Developer settings → Fine-grained tokens → Generate new token:
   Only select repositories → `assistant` (репозиторий кода); Permissions → **Contents: Read and write**,
   **Pull requests: Read and write**. Секрет репозитория данных `ASSISTANT_DEV_TOKEN`.
2. **Workflow** в репозитории данных — `.github/workflows/improve.yml`:

```yaml
name: improve

# «Клод, …» — доработка ассистента голосом. Просьбу пересылает сюда assistant.yml (event_type: improve).
# Логика — в общем коде (actions/improve), этот файл менять не нужно.

on:
  repository_dispatch:
    types: [improve]

permissions:
  contents: write

jobs:
  improve:
    runs-on: ubuntu-latest
    timeout-minutes: 120   # ожидание ответа на план (до 30 мин) + код (обычно 5–20 мин)
    steps:
      - name: Данные
        uses: actions/checkout@v4
        with:
          fetch-depth: 1

      - name: Код ассистента
        uses: actions/checkout@v4
        with:
          repository: chinakkk/assistant
          path: .assistant
          fetch-depth: 1

      - name: Доработка
        uses: ./.assistant/actions/improve
        with:
          text: ${{ github.event.client_payload.text }}
          secrets: ${{ toJSON(secrets) }}
          vars: ${{ toJSON(vars) }}

      - name: Сообщить об ошибке в Telegram
        if: failure()
        env:
          TELEGRAM_BOT_TOKEN: ${{ secrets.TELEGRAM_BOT_TOKEN }}
          TELEGRAM_CHAT_ID: ${{ secrets.TELEGRAM_CHAT_ID }}
          RUN_URL: ${{ github.server_url }}/${{ github.repository }}/actions/runs/${{ github.run_id }}
        run: |
          curl -fsS -o /dev/null "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
            --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
            --data-urlencode "text=💥 Доработка голосом сломалась. Лог: $RUN_URL"
```

Без секрета `ASSISTANT_DEV_TOKEN` фраза «Клод, …» — обычная команда (уйдёт в бэклог).
У бота не должно быть webhook: кнопки читаются через `getUpdates`.
Необязательные переменные данных: `IMPROVE_MODEL` (по умолчанию `opus`), `IMPROVE_WAIT_MIN` (по умолчанию 30).
Расход: доработка — несколько долларов в эквиваленте API (лимиты подписки) и до ~1 часа минут Actions.
