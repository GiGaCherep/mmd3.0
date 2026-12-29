# Military Med Docs (meddoc 2.0)

Автономная веб-система ведения военной медицинской документации на **FastAPI + SQLite**
(документы с грифами, журналы, аптечный учёт, CDSS, PDF-отчёты). Работает без интернета;
может упаковываться в `.exe` через PyInstaller и обслуживать пользователей по локальной сети.

## Возможности

| Модуль | Описание |
|---|---|
| Аутентификация | JWT-токен в cookie `access_token`, bcrypt (SHA-256 прекеш), rate-limit входа по IP |
| Роли и доступ | `admin`, `doctor`, `commander`; грифы документов (`ДСП`, `Секретно`, `Совершенно секретно`) и workflow статусов (`draft → review → approved/rejected`) с проверкой прав |
| Документы | Загрузка файлов (проверка расширения, размера и magic-bytes), ЭЦП через SHA-256 хеш файла, аудит, уведомления, печать |
| Военнослужащие | Карточки, поиск, быстрый ввод через JSON API |
| Журналы | Госпитализированных, инфекционных, выписных, амбулаторный приём; печать и выгрузка |
| Аптека | Учёт препаратов и остатков, категории/места хранения, заявки на пополнение, выдача (списание) с транзакциями; справка из openFDA (по умолчанию отключена) |
| CDSS | Подбор диагнозов по симптомам (локальная база + ShowAPI, отключено по умолчанию), план лечения с рецептами и списанием со склада |
| Отчёты | Сводные PDF-отчёты (reportlab), отчёт по подразделению с учётом дочерних частей, отчёт выдач |
| Администрирование | Пользователи, иерархия подразделений, настройки приложения, журнал аудита, резервное копирование/восстановление (JSON) |

## Структура проекта

```
src/
├── main.py             # точка входа FastAPI, инициализация БД и bootstrap-администратора
├── database.py         # движок SQLAlchemy (SQLite по умолчанию), SessionLocal, get_db
├── models.py           # ORM-модели (роли, пользователи, документы, медзаписи, аптека, CDSS)
├── schemas.py          # Pydantic-схемы и справочники (типы/грифы/статусы документов)
├── security.py         # хеширование паролей (bcrypt + prehash) и JWT
├── dependencies.py     # get_current_user_web/api, require_roles / require_admin и т.д.
├── utils.py            # audit(), notify(), compute_hash(), проверки переходов и грифов
├── pdf_reports.py      # генерация PDF-отчётов
├── pharma_service.py   # внешний справочник лекарств (openFDA, выключается флагом)
├── backup_service.py   # экспорт/импорт всей БД в JSON
├── init_db.py          # создание таблиц + сидирование ролей/настроек
├── create_admin.py     # интерактивное создание администратора
├── check_admin.py      # проверка наличия активных администраторов
├── core/               # config (пути/env), templates (Jinja2 + кэш настроек), rate_limit
├── routers/            # auth, dashboard(+отчёты), documents, servicemen, medical,
│                       # pharmacy, admin, api, profile, analytics, cdss
└── services/           # cdss_service — подбор диагнозов/препаратов
templates/              # Jinja2-шаблоны страниц
static/                 # CSS, favicon
migrations/             # Alembic (свежая полная схема, включая CDSS)
```

## Быстрый старт

```bash
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt

# обязательная настройка SECRET_KEY
echo "SECRET_KEY=$(python -c 'import secrets; print(secrets.token_urlsafe(64))')" > .env

python src/main.py        # сервер: http://127.0.0.1:8000 (+ доступ по локальной сети)
```

При первом запуске создаётся SQLite-база `military_med_docs.db`, роли и
bootstrap-администратор (логин `admin`, случайный пароль — в консоли и в файле
`ADMIN_PASSWORD.txt`, который нужно удалить после смены пароля).

Альтернативная инициализация и миграции:

```bash
python src/init_db.py                 # таблицы + базовые роли/настройки
alembic upgrade head                  # схема через Alembic
python src/create_admin.py            # создать администратора вручную
python src/check_admin.py             # проверить администраторов
```

## Конфигурация (`.env`)

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `SECRET_KEY` | — (обязательно) | Ключ подписи JWT |
| `JWT_ALGORITHM` | `HS256` | Алгоритм JWT |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Срок жизни сессии |
| `DATABASE_URL` | `sqlite:///military_med_docs.db` | Строка подключения SQLAlchemy |
| `APP_HOST` / `APP_PORT` | `0.0.0.0` / `8000` | Привязка сервера |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_BLOCK_MINUTES` | `5` / `15` | Rate-limit входа |
| `PHARMA_EXTERNAL_API_ENABLED` | `false` | Внешний справочник openFDA |
| `CDSS_EXTERNAL_API_ENABLED` | `false` | Внешний CDSS (ShowAPI) |
| `SHOWAPI_APPID` / `SHOWAPI_SIGN` | — | Ключи ShowAPI для CDSS |
| `SQL_ECHO` | `false` | Логирование SQL |

## Сборка exe (desktop-режим)

```bash
pyinstaller --onefile --name meddoc \
  --add-data "templates:templates" --add-data "static:static" \
  src/main.py
```

Все пути (`core/config.py`, `database.py`) корректно работают как из исходников,
так и из замороженного PyInstaller-архива: ресурсы берутся из `sys._MEIPASS`,
данные (БД, uploads, `.env`) — рядом с `.exe`.

## Безопасность

- Пароли: bcrypt (12 раундов) поверх SHA-256 прекеша, защита от timing-атак.
- Файлы: белый список расширений, лимит 20 МБ, проверка содержимого по magic bytes.
- Доступ: RBAC по ролям + матрица грифов и переходов статусов (`core/config.py`).
- Аудит всех значимых действий; подписанные документы проверяются по хешу файла.
- Внешние HTTP-вызовы (openFDA, ShowAPI) отключены по умолчанию — система работает изолированно.

## Лицензия

См. файл `LICENSE`.
