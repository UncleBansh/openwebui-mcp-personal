# Персональные ключи MCP для Open WebUI

[English](README.md) · [История изменений](CHANGELOG.md)

Неофициальный патч для [Open WebUI](https://github.com/open-webui/open-webui). Администратор настраивает общее MCP-подключение, а пользователи вводят свои API-ключи или токены. Open WebUI подставляет их в HTTP-заголовки штатного MCP-клиента. В настройках подключения отображаются компактным списком. Ключи хранятся в SQLite с шифрованием Fernet.

## Установка через Docker Compose

└── owui
    ├── data
    ├── docker-compose.yml
    └── openwebui-mcp-personal
```

```yaml
services:
  open-webui:
    image: ${OPENWEBUI_MCP_IMAGE:-open-webui-personal-mcp:${OWUI_VERSION:-v0.13.5}-v0.3.1}
    build:
      context: ./openwebui-mcp-personal
      args:
        BASE_IMAGE: ghcr.io/open-webui/open-webui:${OWUI_VERSION:-v0.13.5}
        SOURCE_REF: ${OWUI_VERSION:-v0.13.5}
        NODE_HEAP_MB: ${NODE_HEAP_MB:-8192}
    ports:
      - "${OPENWEBUI_BIND_ADDRESS:-127.0.0.1}:${OPENWEBUI_PORT:-3000}:8080"
    volumes:
      - ./data/open-webui:/app/backend/data
    environment:
      WEBUI_SECRET_KEY: ${WEBUI_SECRET_KEY:?Set WEBUI_SECRET_KEY in .env}
      ENABLE_TOOL_SERVERS: "true"
      AIOHTTP_CLIENT_SESSION_TOOL_SERVER_SSL: "true"
      MCP_CREDENTIALS_ENCRYPTION_KEY: ${MCP_CREDENTIALS_ENCRYPTION_KEY:?Set MCP_CREDENTIALS_ENCRYPTION_KEY in .env}
      MCP_CREDENTIALS_DB: /app/backend/data/mcp-credentials.sqlite3
      MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS: ${MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS:-}
    restart: unless-stopped
```

### Новый экземпляр Open WebUI

Понадобится Docker с Compose и доступ к GitHub, GitHub Container Registry и npm во время сборки. По умолчанию сборка интерфейса использует лимит памяти Node.js в 8 ГиБ. При необходимости измените `NODE_HEAP_MB`.

В каталоге проекта скопируйте шаблон [`.env.example`](.env.example).

```bash
cp -n .env.example .env
chmod 600 .env
```

Для нового экземпляра сгенерируйте два разных секрета и внесите их в `.env`.

| Переменная | Команда |
| --- | --- |
| `WEBUI_SECRET_KEY` | `openssl rand -hex 32` |
| `MCP_CREDENTIALS_ENCRYPTION_KEY` | `python3 -c 'import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'` |

[Готовый compose.yaml](compose.yaml) по умолчанию использует Open WebUI [v0.13.5](https://github.com/open-webui/open-webui/releases/tag/v0.13.5). Переменная `OWUI_VERSION` задаёт один и тот же релиз для базового образа и исходников интерфейса. Другие версии могут потребовать адаптации патча.

```bash
docker compose config --quiet
docker compose build open-webui
docker compose up -d --no-build --pull never open-webui
```

На хосте Docker откройте `http://127.0.0.1:3000`. Для смены порта задайте `OPENWEBUI_PORT`, для смены адреса привязки задайте `OPENWEBUI_BIND_ADDRESS`. Для доступа по сети настройте HTTPS. Данные Open WebUI и база ключей в этом примере хранятся в `./data/open-webui/`.

### Подключение к существующему Compose

Сделайте резервную копию данных и конфигурации. Сохраните текущий `WEBUI_SECRET_KEY`, прежний том данных и, если уже используете патч, ключ Fernet и путь к базе MCP. Перед сборкой сохраните локальный тег работающего образа для отката.

1. Разместите проект в папке `openwebui-mcp-personal/` рядом с вашим `compose.yaml`.
2. Перенесите в существующий сервис `open-webui` параметры `image`, `build` и переменные MCP из [примера](compose.yaml). Укажите `build.context: ./openwebui-mcp-personal` и подходящий `OWUI_VERSION`. Сохраните свои порты, тома, сети и остальные переменные.
3. Из каталога существующего Compose проверьте конфигурацию, соберите образ и обновите только сервис Open WebUI.

   ```bash
   docker compose config --quiet
   docker compose build open-webui
   docker compose up -d --no-deps --no-build --pull never open-webui
   ```

Если сервис настроен на готовый образ без `build:`, можно воспользоваться [`build.sh`](build.sh) и [`compose.mcp.yaml`](compose.mcp.yaml). Скрипт использует запущенный контейнер `open-webui` и проверяет, что релиз соответствует образу. Если имя контейнера отличается, задайте `OPENWEBUI_CONTAINER`.

```bash
bash openwebui-mcp-personal/build.sh v0.13.5
docker compose -f compose.yaml -f openwebui-mcp-personal/compose.mcp.yaml config --quiet
docker compose -f compose.yaml -f openwebui-mcp-personal/compose.mcp.yaml \
  up -d --no-deps --no-build --pull never open-webui
```

Передайте `build.sh` релиз установленного образа. При следующих запусках с override сохраняйте оба аргумента `-f`. Для отката задайте `OPENWEBUI_MCP_IMAGE` с локальным тегом предыдущего образа и запустите Compose с `--no-build --pull never`.

## Как настроить MCP

1. В панели администратора откройте **Интеграции → Внешние серверы инструментов**.
2. Добавьте включённое подключение типа **MCP Streamable HTTP**. Задайте постоянный уникальный ID, адрес сервера и права чтения для нужных пользователей или групп.
3. Выберите **Auth: None**. В поле заголовков задайте JSON с переменными. Пример для Redmine:

   ```json
   {"X-Redmine-API-Key": "${MCP_USER_KEY}"}
   ```

   Если шлюзу и приложению нужны отдельные токены, задайте разные переменные.

   ```json
   {
     "Authorization": "Bearer ${MCP_USER_GATEWAY_TOKEN}",
     "X-Redmine-API-Key": "${MCP_USER_REDMINE_KEY}"
   }
   ```

4. Пользователь открывает **Профиль → Настройки → Мои MCP-подключения** и раскрывает нужную строку. Подпись каждого ключа находится рядом с полем. Пустые поля сохраняют прежние значения. После сохранения кнопка **Проверить** получает список инструментов.
5. В новом чате пользователь включает подключение и работает с правами своего токена.

Формат переменной — `${MCP_USER_NAME}`, после `MCP_USER_` идёт заглавная латинская буква, затем заглавные буквы, цифры или подчёркивания. В одном подключении поддерживается до 32 разных имён. Повторяющиеся имена используют одно значение. Длина ключа до 4096 печатных ASCII-символов. Зарезервированные транспортные заголовки не подходят для ключей. Отдельная страница настроек находится по пути `/api/v1/mcp-credentials/ui` на том же адресе после входа в Open WebUI.

По умолчанию используется HTTPS с проверкой сертификатов. Для доверенного внутреннего HTTP задайте через запятую хосты и порты в `MCP_CREDENTIALS_TRUSTED_HTTP_HOSTS`, например `mcp-gateway:4000,redmine.internal`, и пересоздайте контейнер. Запись без порта разрешает только порт 80. При HTTP ключи передаются открытым текстом.

## Хранение и диагностика

- Резервируйте SQLite вместе с соответствующим ключом Fernet и настройками подключений. Храните ключ отдельно от репозитория. Удаление ключа в Open WebUI не отзывает его на внешнем сервисе.
- После смены ID, URL или персональных шаблонов может потребоваться повторный ввод ключей. Для миграции старого `${MCP_USER_KEY}` сохраняйте ID, URL и старые заголовки с этой переменной. Откат на v0.2.1 не читает перенесённые записи с несколькими ключами.
- SQLite рассчитана на один узел Open WebUI. Патч использует штатные проверки прав и MCP-транспорт Open WebUI.
- Если подключения нет в списке, проверьте ID, права пользователя, формат заголовков и настройки HTTP. При ошибке хранилища проверьте права на файл базы и соответствие ключа Fernet.
- Для диагностики запуска используйте `docker compose ps` и `docker compose logs --tail=100 open-webui`.

## Тесты

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m unittest discover -v
```

Автотесты проверяют хранилище, изоляцию пользователей, миграцию, заголовки и установку патча. Тесты API используют заглушку Open WebUI. Перед обновлением версии Open WebUI проверьте полную сборку и подключение к реальному MCP-серверу.

У базового проекта есть [лицензия Open WebUI v0.13.5](https://github.com/open-webui/open-webui/blob/v0.13.5/LICENSE). Отдельная лицензия на патч не заявлена.
