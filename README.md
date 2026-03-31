# Telegram бот записи к мастерам (`aiogram` + `SQLAlchemy` + `PostgreSQL`)

Бот умеет:
- записывать клиентов к мастерам на свободные даты;
- запрашивать номер телефона при записи;
- давать админ-панель для управления слотами и портфолио;
- хранить данные в PostgreSQL.

## Запуск через Docker Compose

1. Создайте `.env`:
```bash
copy .env.example .env
```

2. Заполните в `.env`:
- `BOT_TOKEN` - токен от `@BotFather`;
- `ADMIN_IDS` - ID админов через запятую;
- `DATABASE_URL` - уже готов для `docker compose` по умолчанию.

3. Запустите:
```bash
docker compose up --build -d
```

4. Посмотреть логи:
```bash
docker compose logs -f bot
```

5. Остановить:
```bash
docker compose down
```

Если хотите удалить и данные БД:
```bash
docker compose down -v
```

После изменения `.env` пересоздайте контейнер бота, иначе новые переменные (включая `ADMIN_IDS`) не подхватятся:
```bash
docker compose up -d --build --force-recreate bot
```

## Что внутри compose

- `db` - контейнер PostgreSQL 16 (`postgres:16-alpine`) с volume `postgres_data`.
- `bot` - контейнер вашего aiogram-бота, который стартует после готовности БД.

## Локальный запуск без Docker

1. Установите зависимости:
```bash
pip install -r requirements.txt
```

2. Поднимите PostgreSQL любым способом.

3. В `.env` задайте `DATABASE_URL` под локальный хост, например:
```env
DATABASE_URL=postgresql+asyncpg://booking_user:booking_password@localhost:5432/booking_bot
```

4. Запустите:
```bash
python main.py
```

## Проверка админа

- Команда `/myid` показывает ваш Telegram ID и текущую роль (админ/пользователь).
- Админ-панель открывается по `/admin` или кнопкой `Админ-панель` (кнопка видна только админам).
