# Telegram-бот «Напоминалки»

Минималистичный бот на **aiogram 3.x** + **SQLite** + **APScheduler**.
Создаёт текстовые напоминания на конкретную дату/время и автономно
отправляет их в чат.

## Возможности

| Команда      | Что делает                                                   |
|--------------|--------------------------------------------------------------|
| `/start`     | Приветствие, регистрация пользователя, краткая инструкция    |
| `/help`      | Справка по командам                                          |
| `/add`       | Создать напоминание (FSM: сначала дата/время, потом текст)   |
| `/list`      | Показать активные (будущие) напоминания пользователя         |
| `/del <ID>`  | Удалить напоминание по ID (только своё)                      |
| `/repeat`    | Интервал повторов непрочитанных (`/repeat 5`, `/repeat off`) |
| `/app`       | Открыть мини-приложение (если настроен оператором)        |
| `/info`      | Описание бота, для чего он, контакт автора                   |
| `/cancel`    | Прервать текущий ввод                                        |

Фоновая задача каждые 30 секунд достаёт из БД наступившие напоминания и
присылает их в чат с inline-кнопкой **«✅ Прочитал»**. Пока пользователь её
не нажмёт, бот будет повторять отправку каждые `users.repeat_interval_minutes`
минут (по умолчанию 5; настраивается командой `/repeat`). После нажатия —
запись помечается `acknowledged_at_utc` и больше не повторяется.

## Структура проекта

```
reminder_bot/
├── bot.py                 # точка входа
├── config.py              # загрузка .env, пути, TZ
├── database.py            # SQLite: схема и CRUD
├── scheduler.py           # APScheduler-фоновая отправка
├── states.py              # FSM-состояния для /add
├── handlers/
│   ├── __init__.py        # сборка корневого Router
│   ├── common.py          # /start, /help, /info, /cancel
│   ├── add.py             # /add (FSM)
│   ├── list_reminders.py  # /list
│   ├── delete.py          # /del <ID>
│   ├── repeat.py          # /repeat — интервал повторов
│   ├── ack.py             # callback «✅ Прочитал»
│   └── webapp.py          # /app + обработка web_app_data
├── docs/                   # Telegram Mini App (для GitHub Pages)
│   ├── index.html
│   ├── style.css
│   └── app.js
├── requirements.txt
├── .env.example           # шаблон переменных окружения
├── .gitignore
└── README.md
```

База `reminders.db` создаётся автоматически рядом с `bot.py`
при первом запуске.

## Локальный запуск

Понадобится Python 3.10+ (нужен `zoneinfo` из стандартной библиотеки).

```bash
git clone <ваш-репозиторий>
cd reminder_bot

python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt

cp .env.example .env
# откройте .env и впишите BOT_TOKEN от @BotFather
# при желании поменяйте BOT_TZ (по умолчанию Europe/Moscow)

python bot.py
```

Если всё хорошо — в логах увидите `Бот стартует. Жмём polling...`,
а в Telegram бот ответит на `/start`.

---

# Деплой на PythonAnywhere

PythonAnywhere — самый простой хостинг для long-polling Telegram-ботов:
не нужен публичный URL/webhook, бот работает «изнутри».

## 1. Создайте аккаунт и проверьте версию Python

1. Зарегистрируйтесь на <https://www.pythonanywhere.com/>.
2. На главной (Dashboard) проверьте, что доступен Python ≥ 3.10
   (актуально для современного PythonAnywhere — есть 3.10/3.11/3.12).
   В этом гайде используем **Python 3.10**, при необходимости подставьте
   свою версию во все команды.

## 2. Загрузите файлы проекта

Есть три способа — выбирайте удобный.

### Вариант A. Через `git clone` (рекомендуется)

Открой **Consoles → Bash** и выполни:

```bash
cd ~
git clone https://github.com/<ваш-логин>/<ваш-репозиторий>.git reminder_bot
cd reminder_bot
ls
```

### Вариант B. Через веб-интерфейс Files

1. На вкладке **Files** создайте папку `reminder_bot/` в `/home/<username>/`.
2. Зайдите внутрь и для каждого файла нажмите **Upload a file**.
   Не забудьте `handlers/` со всеми вложенными файлами (создайте папку
   и загрузите файлы внутрь).
3. Файлы `__pycache__/`, `venv/`, `.env`, `*.db` загружать **не нужно**.

### Вариант C. Архивом

Локально упакуйте проект (без `venv` и `__pycache__`):

```bash
zip -r reminder_bot.zip reminder_bot -x '*/venv/*' '*/__pycache__/*' '*.db'
```

Загрузите `reminder_bot.zip` через **Files**, затем в Bash-консоли:

```bash
cd ~
unzip reminder_bot.zip
```

## 3. Создайте виртуальное окружение и установите зависимости

В **Consoles → Bash**:

```bash
cd ~/reminder_bot
python3.10 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Проверьте, что aiogram импортируется:

```bash
python -c "import aiogram; print(aiogram.__version__)"
```

## 4. Создайте `.env` на сервере

В Bash-консоли:

```bash
cd ~/reminder_bot
cp .env.example .env
nano .env       # либо используйте редактор Files
```

Впишите ваш токен:

```
BOT_TOKEN=123456789:AAEexampleAAEexampleAAEexampleAAEexample
BOT_TZ=Europe/Moscow
```

Сохраните (`Ctrl+O`, `Enter`, `Ctrl+X` для nano).

> Бот падает с понятной ошибкой, если `BOT_TOKEN` не задан, — это намеренно.

## 5. Тестовый запуск из Bash-консоли

```bash
cd ~/reminder_bot
source venv/bin/activate
python bot.py
```

Вы должны увидеть лог:

```
... [INFO] reminder_bot: Бот стартует. Жмём polling...
... [INFO] aiogram.dispatcher: Start polling
```

Откройте бота в Telegram, отправьте `/start`, проверьте `/add`, `/list`,
`/del`. Когда убедились, что всё работает — нажмите `Ctrl+C`, чтобы остановить.

> Полученная база `reminders.db` лежит **рядом с `bot.py`**
> (`/home/<username>/reminder_bot/reminders.db`) благодаря абсолютному
> пути из `config.py`. Никаких дублей в `~/` не появится.

## 6. Постоянный запуск

### 6.1. Free-аккаунт (без Always-on tasks)

На бесплатном тарифе нет «Always-on tasks». Запуск из Bash-консоли
действительно работает, **но**:

- консоль автоматически закрывается примерно через **2 часа неактивности**
  и убивает процесс бота;
- даже если не закрывается, ваши консоли периодически переезжают на
  новый сервер при обслуживании, и процесс умирает.

Вывод: на free-плане бот будет работать только пока вы держите
вкладку Bash-консоли открытой и время от времени с ней взаимодействуете.
**Для продакшна это не годится** — апгрейдитесь либо используйте другой
бесплатный хостинг (Railway, Fly.io, Yandex Cloud Free, домашний сервер,
Raspberry Pi и т.п.).

Если всё же хочется погонять на free:

```bash
cd ~/reminder_bot
source venv/bin/activate
nohup python bot.py > bot.log 2>&1 &
disown
```

`nohup` + `disown` помогают пережить закрытие консоли, но не помогают
от плановых перезапусков серверов PythonAnywhere.

### 6.2. Платный аккаунт — Always-on task (правильный способ)

1. Зайдите в **Tasks** на верхней панели PythonAnywhere.
2. Раздел **Always-on tasks** → **Create a new always-on task**.
3. В поле команды впишите **одной строкой**:

   ```
   bash -lc 'cd ~/reminder_bot && source venv/bin/activate && python bot.py'
   ```

   PythonAnywhere перезапустит этот процесс автоматически, если он упадёт.

4. Сохраните. Через минуту таск получит статус **Running**.
5. Логи смотрите кнопкой рядом с таском (вывод в файл `*.log` в `~/`).
6. Когда обновляете код — сначала `git pull` (или загрузите файлы),
   при необходимости `pip install -r requirements.txt`, затем нажмите
   **Restart** у always-on task.

> Не запускайте одновременно бота из Bash-консоли и из always-on task —
> Telegram отдаёт обновления только одному long-polling-клиенту,
> второй будет получать ошибку «terminated by other getUpdates request».

## 7. Обновление бота

```bash
cd ~/reminder_bot
git pull                              # или перезалейте файлы
source venv/bin/activate
pip install -r requirements.txt       # если зависимости менялись
# затем Tasks → Always-on tasks → Restart
```

## 8. Резервная копия БД

База — обычный файл `~/reminder_bot/reminders.db`. Скачайте его
через **Files** или скопируйте в безопасное место:

```bash
cp ~/reminder_bot/reminders.db ~/reminder_bot/reminders.backup.$(date +%F).db
```

## 9. Частые проблемы

| Симптом                                         | Причина / решение                                                                 |
|--------------------------------------------------|------------------------------------------------------------------------------------|
| `RuntimeError: Переменная окружения BOT_TOKEN не задана` | Нет `.env` или он лежит не рядом с `bot.py`. Создайте `~/reminder_bot/.env`.       |
| `TelegramConflictError: terminated by other getUpdates` | Два инстанса бота параллельно. Остановите лишний (консоль или always-on task).      |
| Напоминания приходят со сдвигом по времени      | Проверьте `BOT_TZ` в `.env`. PythonAnywhere по умолчанию работает в UTC; код это учитывает, но пользователь должен видеть свою TZ. |
| База дублируется в `~/` или в другом месте      | Проверьте, что `bot.py` запускался из `~/reminder_bot` и что `config.py` не правился: `DB_PATH` строится через `Path(__file__).resolve().parent`. |
| `ModuleNotFoundError: aiogram`                  | Не активирован venv: `source ~/reminder_bot/venv/bin/activate`.                   |

## 10. Часовые пояса — как изменить

По умолчанию пользователь вводит время по Москве (`Europe/Moscow`).
В БД всё хранится в **UTC** (ISO-8601), поэтому смена TZ не ломает существующие
записи — только меняет, как пользователь видит и вводит время.

Чтобы сменить часовой пояс — отредактируйте `.env`:

```
BOT_TZ=UTC
# или
BOT_TZ=Asia/Almaty
# или
BOT_TZ=Europe/Kyiv
```

Полный список значений: <https://en.wikipedia.org/wiki/List_of_tz_database_time_zones>.
После изменения — перезапустите бота (Restart на always-on task).

---

## 11. Telegram Mini App (опционально)

В репо лежит готовое мини-приложение в папке `docs/` — это статический
HTML/JS, который Telegram показывает поверх чата. Через него удобно
создавать напоминания (нативные date/time-picker'ы вместо ручного ввода
`ДД.ММ.ГГГГ ЧЧ:ММ`).

**Бэкенд для мини-апки не нужен.** При сабмите формы вызывается
`Telegram.WebApp.sendData(json)`, бот ловит это как обычное сообщение
через long-polling и создаёт напоминание. Поэтому хостить мини-апку можно
бесплатно где угодно с HTTPS — например, на **GitHub Pages**.

### Шаг 1. Включить GitHub Pages

1. Откройте свой репо на GitHub → **Settings** → **Pages**.
2. **Source**: выберите `Deploy from a branch`.
3. **Branch**: `main`, **Folder**: `/docs`. Save.
4. Через ~1–2 минуты GitHub покажет URL вида
   `https://<ваш-логин>.github.io/<имя-репо>/`. Откройте его в браузере —
   должна открыться форма «Новое напоминание» (без Telegram-контекста
   она не сможет ничего отправить, но это норма).

### Шаг 2. Прописать URL боту

Откройте `.env` рядом с `bot.py`, добавьте:

```
WEBAPP_URL=https://<ваш-логин>.github.io/<имя-репо>/
```

Перезапустите бота. После старта в меню `/` появится команда `/app`.

### Шаг 3. Использовать

В Telegram — `/app` → бот пришлёт сообщение с кнопкой
«📝 Создать через мини-приложение» (Reply-клавиатура). Тапаете кнопку →
Telegram открывает мини-апку → выбираете дату/время в нативных пикерах,
вводите текст, жмёте «Создать» → мини-апка закрывается, бот в чате
подтверждает создание напоминания.

### Замечания

* `Telegram.WebApp.sendData(...)` работает **только** если мини-апку
  открыли через KeyboardButton (так делает `/app`). Из inline-кнопок и
  Menu-кнопки этот вызов не работает — в этих случаях нужен HTTPS-эндпойнт
  и валидация `initData`. В текущей минимальной реализации этого не нужно.
* Мини-приложение не запоминает состояние, не показывает список напоминаний
  и не умеет ничего удалять — для этих сценариев используйте `/list`,
  `/del`, `/repeat`. Поведение `/add` через мини-апку и через текстовую
  команду полностью совместимо: записи попадают в одну и ту же БД.
* `WEBAPP_URL` можно сменить в любой момент: например, перевезти мини-апку
  с GitHub Pages на Cloudflare Pages — поменяйте URL в `.env` и
  перезапустите бота.
