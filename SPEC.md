# «Умная очередь на сдачу» — спецификация MVP

Курс «Управление IT-проектами», группа М8О-314БВ-24.
Команда: Дылдин Сергей (PM, backend), Василянская Алёна (backend + frontend),
Лоскутова Анастасия (backend + frontend), Дробышев Егор (аналитик / PO, тестирование, дизайн).

## 1. Что делаем

Веб-сервис, который заменяет живую очередь на сдаче лабораторных: преподаватель заранее
задаёт пару и минуты на студента, студенты записываются по ссылке, и все видят таблицу —
кто когда сдаёт и успеет ли: **сдаст / под вопросом / не успеет**.

Границы — из устава (слайд 3):

| SCOPE IN — MVP | SCOPE OUT — вторая фаза |
|---|---|
| 1. Преподаватель создаёт сдачу: дата, пара, ~минут на студента | Приложения iOS / Android |
| 2. Студент записывается по ссылке и сам указывает, какую работу сдаёт | Вход через ЛК МАИ, связь с расписанием |
| 3. Таблица очереди с прогнозом | Уведомления в Telegram и на почту |
| 4. Отметка «сдал / не сдал / перенос» → прогноз пересчитывается вживую | Аналитика успеваемости для кафедры |
| + Регистрация пользователей и админка доступа преподавателей | Автоперенос «не успевших» на следующую сдачу |

Приёмка (слайд 4): создаём сдачу → 10 записей → отмечаем сдачи → прогноз меняется у всех вживую.

### Бэклог (не делаем сейчас)

- **Сортировка очереди по правилам преподавателя** — например, по числу уже сданных лаб, по долгам,
  по работе. Настраивается в сдаче; сейчас порядок только по времени записи.
- Подтверждение почты при регистрации, сброс пароля.
- Ограничение регистрации (домен МАИ / инвайт).

## 2. Стек и почему

| Что | Выбор | Почему |
|---|---|---|
| Backend | Python 3.12+, **FastAPI** | Решение команды; async и WebSocket из коробки, автодоки `/docs` |
| Шаблоны | **Jinja2** (рендер на сервере) + немного чистого JS | Один язык на всю команду, нет отдельной сборки фронта |
| БД | **PostgreSQL 16** | Данные живут между перезапусками; уникальность и транзакции при одновременной записи |
| ORM / миграции | SQLAlchemy 2.0 (синхронный) + Alembic | Синхронный проще в отладке; FastAPI сам выносит его в пул потоков |
| Пароли | argon2 | Стандартный медленный хеш |
| Вживую | WebSocket `/ws/s/{code}` | Требование приёмки «меняется вживую» |
| Локально | Docker Compose (только Postgres) | Одна команда — и у всех одинаковая БД |

Отдельный SPA (React) и JSON-API не делаем: для десятка страниц это удвоит работу. JSON-API
появится во второй фазе вместе с Telegram-ботом (бот — клиент к API).

Референс — [FunAndChecks](https://github.com/yashelter/FunAndChecks): оттуда только идея
«событие очереди + записи со статусами» и обновление по подписке. Код и структуру не копируем.

## 3. Роли и доступ

| Роль | Как получить | Что может |
|---|---|---|
| **Студент** | Сам регистрируется на `/register` | Видит очереди по ссылке, записывается (итерация 3) |
| **Преподаватель** | Студенту выдаёт администратор в `/admin` | Создаёт сдачи, видит свои, отмечает сдачи |
| **Администратор** | `python -m app.cli make-admin --email ...` (уже зарегистрированному) | Всё, что преподаватель, + выдаёт и снимает доступ преподавателя |

Роль администратора с сайта не меняется — только из терминала: так нельзя случайно
остаться без админа или раздать админку через интерфейс.

## 4. Схема взаимодействия

### 4.1. Компоненты

```
   Студент                    Преподаватель                 Администратор
   регистрация, вход          вход (роль teacher)           вход (роль admin)
        │                            │                            │
        │ HTML-формы, cookie-сессия, WebSocket «очередь изменилась»
        ▼                            ▼                            ▼
 ┌─────────────────────────────────────────────────────────────────────┐
 │                         FastAPI  (app/)                             │
 │                                                                     │
 │ routers/auth     routers/student   routers/teacher   routers/admin  │
 │ регистрация,     очередь по        сдачи, отметки    выдача доступа │
 │ вход, выход      ссылке, запись         │                 │         │
 │      │                │                 │                 │         │
 │      ▼                ▼                 ▼                 ▼         │
 │ security.py ── проверка роли: current_user / current_teacher /      │
 │                current_admin                                        │
 │      │                │                 │                 │         │
 │      ▼                ▼                 ▼                 ▼         │
 │ services/users   services/queue   services/sessions  services/users │
 │                       │   │                                         │
 │                       │   └──▶ realtime.py ──▶ routers/ws («changed»)
 │                       ▼                                             │
 │              services/forecast — время и прогноз, чистая логика     │
 │                       │                                             │
 │                       ▼                                             │
 │              models.py (SQLAlchemy) ── db.py                        │
 └───────────────────────┬─────────────────────────────────────────────┘
                         ▼
                   PostgreSQL 16
          users · queue_sessions · queue_entries
```

Правило слоёв: **роутеры не трогают БД напрямую** — только через `services/`.
`forecast.py` не ходит в БД: на входе записи, на выходе прогноз.

### 4.2. Сценарий «регистрация и доступ преподавателя»

```
Пользователь         routers/auth          services/users              PostgreSQL
     │ POST /register      │                      │                         │
     │ (ФИО, группа,       │ register(...) ─────▶ │ INSERT users            │
     │  почта, пароль ×2)  │                      │ role = student ───────▶ │
     │ ◀─ cookie, redirect /: «попросите администратора выдать доступ»       │

Администратор        routers/admin          services/users
     │ GET /admin          │ list_users ────────▶ │ ──────────────────────▶ │
     │ POST /admin/users/7/teacher (allowed=true) │                         │
     │────────────────────▶│ set_teacher_access ▶ │ UPDATE role = teacher ▶ │
     │ ◀─ redirect /admin: у пользователя 7 роль «преподаватель»            │
```

### 4.3. Сценарий «преподаватель создаёт сдачу»

```
Преподаватель          routers/teacher         services/sessions           PostgreSQL
     │ POST /sessions/new     │                        │                        │
     │ (название, дата,       │ current_teacher        │                        │
     │  пара, мин/студ)       │ create_session(...) ─▶ │ INSERT queue_sessions ▶│
     │                        │                        │ код ссылки «k7m2qx»    │
     │ ◀─ redirect /sessions/{id}: ссылка /s/k7m2qx — раздать группе            │
```

### 4.4. Сценарий «студент записывается» (итерация 3)

```
Студент             routers/student      services/queue     forecast    realtime    Все открытые
   │ GET /s/k7m2qx         │                   │                │           │       страницы
   │─────────────────────▶ │ таблица + форма   │                │           │           │
   │ POST /s/k7m2qx/join   │ current_user      │                │           │           │
   │ (какую работу сдаёт)  │ join(...) ──────▶ │ INSERT entry   │           │           │
   │                       │                   │ ────────────────────────▶  │ «changed» │
   │ ◀─ redirect /s/...    │                   │                │           │ ────────▶ │
   │                       │                   │                │           │  GET /s/k7m2qx/table
   │                       │ table(...) ─────▶ │ build_forecast ▶│           │           │
   │                       │ ── HTML-фрагмент таблицы ──────────────────────────────▶   │
```

ФИО и группа берутся из аккаунта студента, работу он вводит сам при записи.

### 4.5. Сценарий «преподаватель отмечает сдачу» (итерация 3)

```
Преподаватель        routers/teacher        services/queue              realtime      Студенты
     │ POST .../entries/7/start  │                │                         │             │
     │─────────────────────────▶ │ start_check ─▶ │ status: checking        │             │
     │ POST .../entries/7/pass   │                │                         │             │
     │─────────────────────────▶ │ finish(passed)▶│ status: passed ───────▶ │ «changed» ─▶│
     │                           │                │                         │  прогноз    │
     │                           │                │                         │  пересчитан │
```

По WebSocket гоняем только сигнал «changed», таблицу клиент перезапрашивает обычным GET:
одна логика рендера для первой загрузки и для обновлений.

## 5. Модель данных

```
users 1 ──< queue_sessions 1 ──< queue_entries >── 1 users
          (teacher_id)                            (user_id — студент)
```

| Таблица | Поля | Комментарий |
|---|---|---|
| `users` | id, full_name, email (unique), group_name?, password_hash, role, created_at | `role`: student / teacher / admin |
| `queue_sessions` | id, teacher_id, title, starts_at, ends_at, minutes_per_student, at_risk_minutes (=20), code (unique), is_open, created_at | «Сдача» — одна пара приёма. `code` — короткий код для ссылки |
| `queue_entries` | id, session_id, user_id, work_title, status, joined_at, started_at, finished_at | Запись студента; `work_title` вводит сам студент |

**Статус записи** — что происходит с человеком:
`waiting` → `checking` → `passed` / `failed` / `postponed`; плюс `cancelled` (вышел сам).

**Прогноз** (сдаст / под вопросом / не успеет) в БД **не хранится** — считается на каждый
запрос из текущей очереди, поэтому не может «разъехаться» с реальностью.

Данные: ФИО, группа, почта и хеш пароля. Паролей ЛК МАИ не храним (слайд 8).

## 6. Расчёт прогноза — `services/forecast.py`

1. Порядок: сначала `checking`, затем `waiting` по времени записи (`joined_at`).
   Сортировка по правилам преподавателя — бэклог, раздел 1.
2. Темп `pace` = `minutes_per_student`. Когда в сдаче закончено ≥ 3 человек — медиана их
   фактической длительности (`finished_at − started_at`). Ответ на риск «оценка времени
   неточна» со слайда 9.
3. Курсор времени = `max(starts_at, now)`. У `checking` ожидаемый конец = `started_at + pace`
   (но не раньше `now`); курсор сдвигается туда.
4. Каждый `waiting`: начало = курсор, конец = начало + pace, курсор = конец.
5. Прогноз по концу сдачи: `конец ≤ ends_at − at_risk_minutes` → **сдаст**;
   `конец ≤ ends_at` → **под вопросом**; иначе → **не успеет**.

Проверка на примере со слайда 4 (пара 10:45–12:15, 10 мин, «под вопросом» = последние 20 мин):

| # | Начало | Конец | Прогноз |
|---|---|---|---|
| 1 | 10:45 | 10:55 | сдаст |
| 7 | 11:45 | 11:55 | сдаст (11:55 ≤ 11:55) |
| 8 | 11:55 | 12:05 | под вопросом |
| 9 | 12:05 | 12:15 | под вопросом |
| 10 | 12:15 | 12:25 | не успеет |

## 7. Маршруты

| Метод | Путь | Кто | Что |
|---|---|---|---|
| GET/POST | `/register` | все | Регистрация (роль student), сразу вход |
| GET/POST | `/login`, POST `/logout` | все | Вход по почте и паролю, cookie-сессия |
| GET | `/` | вошедшие | Преподаватель — мои сдачи; студент — подсказка |
| GET/POST | `/sessions/new` | преподаватель | Создать сдачу |
| GET | `/sessions/{id}` | преподаватель | Управление: таблица, ссылка |
| POST | `/sessions/{id}/entries/{entry_id}/{start\|pass\|fail\|postpone}` | преподаватель | Отметки (итерация 3) |
| GET | `/admin` | администратор | Пользователи и роли |
| POST | `/admin/users/{id}/teacher` | администратор | `allowed=true/false` — выдать / снять доступ |
| GET | `/s/{code}` | все | Очередь по ссылке |
| POST | `/s/{code}/join`, `/s/{code}/leave` | студент | Записаться / выйти (итерация 3) |
| GET | `/s/{code}/table` | все | HTML-фрагмент таблицы (итерация 4) |
| WS | `/ws/s/{code}` | все | Сигнал «changed» (итерация 4) |
| GET | `/health` | — | Проверка, что сервис жив |

## 8. Структура проекта

```
smart_queue/
├── SPEC.md                 этот документ
├── README.md               как запустить
├── requirements.txt        версии зафиксированы
├── pyproject.toml          настройки pytest
├── .env.example            DATABASE_URL, SECRET_KEY
├── docker-compose.yml      PostgreSQL для разработки
├── alembic.ini
├── migrations/             миграции Alembic (env.py берёт модели из app.models)
│   └── versions/           первая миграция: users, queue_sessions, queue_entries
├── app/
│   ├── main.py             сборка приложения: middleware, static, роутеры, /health
│   ├── config.py           настройки из .env, часовой пояс
│   ├── db.py               engine, сессия, Base, зависимость get_db
│   ├── models.py           таблицы (раздел 5)
│   ├── security.py         хеш паролей, current_user / current_teacher / current_admin
│   ├── realtime.py         подписки WebSocket, рассылка «changed» (итерация 4)
│   ├── render.py           Jinja2Templates, фильтры времени, подписи статусов и ролей
│   ├── cli.py              make-admin
│   ├── services/
│   │   ├── forecast.py     расчёт времени и прогноза (раздел 6)
│   │   ├── users.py        регистрация, выдача доступа преподавателя
│   │   ├── sessions.py     создать / найти сдачу, пары МАИ
│   │   └── queue.py        таблица с прогнозом; запись и отметки — итерация 3
│   ├── routers/
│   │   ├── auth.py         /register, /login, /logout
│   │   ├── teacher.py      /, /sessions/...
│   │   ├── student.py      /s/{code}...
│   │   ├── admin.py        /admin...
│   │   └── ws.py           /ws/s/{code}
│   ├── templates/
│   │   ├── base.html, login.html, register.html
│   │   ├── teacher/        dashboard, session_new, session_manage
│   │   ├── student/        home, queue
│   │   ├── admin/          users
│   │   └── partials/       queue_table — общий фрагмент таблицы
│   └── static/
│       ├── css/app.css
│       └── js/live.js      WebSocket → перезапрос таблицы (итерация 4)
└── tests/
    ├── conftest.py         тестовая БД queue_test, фабрика пользователей
    ├── test_forecast.py    таблица со слайда 4, порядок, темп по факту
    ├── test_register.py    регистрация, повторный вход, ошибки формы
    ├── test_teacher.py     вход, создание сдачи, доступ по роли
    ├── test_admin.py       выдача и снятие доступа преподавателя
    ├── test_student.py     страница очереди: статусы как на слайде 4
    └── test_health.py
```

## 9. Зоны ответственности

По диаграмме Ганта из презентации (WBS 2.1–2.5, 3.1). Владелец файла делает в нём изменения
и отвечает за его тесты; остальные правят через PR с ревью владельца.

| Кто | WBS | Файлы |
|---|---|---|
| **Дылдин Сергей** — PM, backend | 2.1, 2.2, 2.4, 2.5 | `app/models.py`, `app/db.py`, `app/config.py`, `app/main.py`, `migrations/`, `alembic.ini`, `docker-compose.yml`, `requirements.txt`, `pyproject.toml`, `app/services/sessions.py`, `app/services/queue.py` |
| **Василянская Алёна** — backend + frontend | 2.2, 2.3, 2.5 | `app/security.py`, `app/services/users.py`, `app/cli.py`, `app/routers/auth.py`, `app/routers/admin.py`, `app/routers/teacher.py`, `templates/login.html`, `templates/register.html`, `templates/teacher/*`, `templates/admin/*`; тесты `test_register.py`, `test_admin.py`, `test_teacher.py` |
| **Лоскутова Анастасия** — backend + frontend | 2.3, 2.4 | `app/services/forecast.py`, `app/routers/student.py`, `app/routers/ws.py`, `app/realtime.py`, `app/static/js/live.js`, `templates/student/*`, `templates/partials/queue_table.html`; тесты `test_forecast.py`, `test_student.py` |
| **Дробышев Егор** — аналитик / PO, QA, дизайн | 1.1, 1.2, 3.1 | `SPEC.md`, `README.md`, `app/static/css/app.css`, `templates/base.html`, `app/render.py`, `tests/conftest.py`, сценарий приёмки (`tests/test_acceptance.py` — итерация 4) |

Правила для git:
- `main` — только через PR, ревьюит Сергей; PR с тестами смотрит ещё Егор.
- Ветка на задачу: `feature/<что>` (например `feature/student-join`).
- **Миграции создаёт только владелец `models.py`** — иначе в Alembic появятся две «головы».
  Нужна новая колонка — договариваетесь с Сергеем, он правит модель и делает миграцию.
- Перед PR: `pytest` зелёный (Postgres из Compose запущен).

Порядок итераций:
1. Модели + миграция, `forecast.py` с тестом по таблице из раздела 6. — **готово**
2. Регистрация, роли и админка, создание сдачи, страница очереди со статичной таблицей. — **готово**
3. Запись студента (работа — его поле), отметки преподавателя.
4. WebSocket: обновление вживую. Прогон сценария приёмки.
