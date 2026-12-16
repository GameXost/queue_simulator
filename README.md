# Умная очередь на сдачу

Преподаватель задаёт пару и время на студента, затем делится ссылкой на сдачу. Студенты
записываются по ссылке и указывают работу. При записи, выходе и отметке результата
в открытых окнах обновляется прогноз «сдаст / под вопросом / не успеет».

Курс «Управление IT-проектами», группа М8О-314БВ-24. Архитектура, схема взаимодействия и
границы MVP — в [SPEC.md](SPEC.md).

## Запуск

```bash
docker compose up -d db
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

Открыть http://localhost:8000/register и зарегистрироваться — аккаунт будет студенческим.
Первого администратора назначить из терминала:

```bash
.venv/bin/python -m app.cli make-admin --email ваша@почта
```

Дальше администратор выдаёт доступ преподавателям на http://localhost:8000/admin.

WebSocket-подписки хранятся в памяти приложения. Запускайте один процесс Uvicorn.
Для общего запуска задайте собственный `SECRET_KEY` в `.env`.

## Тесты

Для прогона нужен PostgreSQL. Набор создаёт отдельную схему в `queue_test` и удаляет
её после завершения. Адрес тестовой БД можно задать через `TEST_DATABASE_URL`.

```bash
.venv/bin/pytest
```

Новая миграция после правки `app/models.py`:

```bash
.venv/bin/alembic revision --autogenerate -m "что поменялось"
```
