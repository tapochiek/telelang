# TeleLang 0.2.0

**TeleLang** — предметно-ориентированный язык программирования (DSL) для разработки полнофункциональных Telegram-ботов (на базе `aiogram 3.x`) и юзерботов (на базе `Telethon` MTProto).

Компилятор переводит файлы .tl в асинхронный Python. Для разработки доступны локальный эмулятор, просмотр SQLite и установка модулей из GitHub. [Изменения в версии 0.2.0](CHANGELOG.md).

---

## 📑 Оглавление

1. [Быстрый старт за 1 минуту](#1-быстрый-старт-за-1-минуту)
2. [CLI утилита tele (Все команды консоли)](#2-cli-утилита-tele-все-команды-консоли)
3. [Структура файлов и точки входа](#3-структура-файлов-и-точки-входа)
4. [Декларации верхнего уровня](#4-декларации-верхнего-уровня)
   - [`token`](#token)
   - [`bot`](#bot)
   - [`userbot`](#userbot)
   - [`command`](#command)
   - [`on message`](#on-message)
   - [`function`](#function)
   - [`database`](#database)
   - [`state`](#state)
   - [`roles`](#roles)
   - [`api`](#api)
   - [`ai`](#ai)
   - [`every` (планировщик)](#every-планировщик)
   - [`antispam`](#antispam)
   - [`locales`](#locales)
   - [`inline_query`](#inline_query)
   - [`import`](#import)
5. [События и Хуки (Middlewares)](#5-события-и-хуки-middlewares)
   - [`before_command` и `after_command`](#before_command-и-after_command)
   - [`on_error`](#on_error)
   - [`on_member_join` и `on_member_leave`](#on_member_join-и-on_member_leave)
   - [`on_payment`](#on_payment)
   - [`on_join_request`](#on_join_request)
   - [`on_poll_answer`](#on_poll_answer)
   - [`on_checklist_task_done`](#on_checklist_task_done)
6. [Инструкции и действия (Statements)](#6-инструкции-и-действия-statements)
   - [`send`, `send photo`, `video_note`, `document`](#send-send-photo-video_note-document)
   - [Удаление сообщения](#delete-message)
   - [Бан участника](#ban-user)
   - [Временный мут](#mute-user-for-30-minutes)
   - [Кик участника](#kick-user)
   - [Закреп текущего сообщения](#pin-message)
   - [Закреп сообщения по ответу](#pin-reply)
   - [Кнопка Mini App](#кнопка-mini-app)
   - [Данные из Mini App](#on-webapp_data)
   - [`send_to`](#send_to)
   - [`broadcast`](#broadcast)
   - [`buttons` (Inline кнопки и URL)](#buttons-inline-кнопки-и-url)
   - [`ask` и `save`](#ask-и-save)
   - [`react` и `remove_reaction`](#react-и-remove_reaction)
   - [`send poll` и `send quiz`](#send-poll-и-send-quiz)
   - [`send checklist`](#send-checklist)
   - [`send rich`](#send-rich)
   - [`send_invoice`](#send_invoice)
   - [`stream reply from ai`](#stream-reply-from-ai)
   - [`let`, `if / else`, присваивания и операции](#let-if--else-присваивания-и-операции)
   - [`log`](#log)
7. [Контекстные переменные и операторы](#7-контекстные-переменные-и-операторы)
   - [Стандартные выражения](#стандартные-выражения)
8. [Docker & Деплой (`tele docker`)](#8-docker--деплой-tele-docker)
9. [Сборка в чистый Python (`tele build`)](#9-сборка-в-чистый-python-tele-build)
10. [Локальное тестирование без сети (`tele test`)](#10-локальное-тестирование-без-сети-tele-test)
11. [Пакеты GitHub](#11-пакеты-github)
12. [Локальная панель разработки](#12-локальная-панель-разработки)

---

## 1. Быстрый старт за 1 минуту

### Установка
Требуется Python 3.10 или новее. В активном виртуальном окружении выполните следующие команды.
```bash
git clone https://github.com/tapochiek/telelang.git
cd telelang
pip install -e .
```

### Первый бот (`bot.tl`)
```telelang
bot "MyFirstBot"

command "/start" {
    send "Привет, {user.name}! Добро пожаловать в TeleLang."
    buttons {
        "🚀 Узнать больше" -> show_info()
        "🌐 Официальный сайт" -> url("https://telegram.org")
    }
}

function show_info() {
    send "TeleLang компилирует простой код в чистый aiogram 3!"
}
```

### Запуск
Для проверки без Telegram выполните `tele ui bot.tl` или `tele test bot.tl`. Для реального запуска создайте рядом с файлом бота `.env` со строкой `BOT_TOKEN=...` и подставьте токен от @BotFather. Не добавляйте .env в Git.

```bash
tele dev bot.tl
```

---

## 2. CLI утилита `tele` (Все команды консоли)

| Команда | Описание | Примеры вызова |
| :--- | :--- | :--- |
| **`tele dev`** | Запуск в режиме разработки с **авто-перезагрузкой (hot-reload)** при изменении файлов | `tele dev bot.tl`<br>`tele dev .`<br>`tele dev ./mybot` |
| **`tele run`** | Запуск бота в боевом режиме (production) | `tele run bot.tl`<br>`tele run .` |
| **`tele build`** | Сборка в автономный чистый Python-проект (`<имя>_py/`) или отдельный файл | `tele build mybot/`<br>`tele build bot.tl`<br>`tele build bot.tl -o bot.py` |
| **`tele docker`** | Генерация готовых **`Dockerfile`**, **`docker-compose.yml`** и **`.dockerignore`** под проект | `tele docker .`<br>`tele docker mybot/` |
| **`tele test`** | **Локальный интерактивный эмулятор** в терминале без интернета и подключения к Telegram | `tele test bot.tl`<br>`tele test .` |
| **`tele check`** | Проверка синтаксиса, типов и отсутствия циклических импортов | `tele check bot.tl`<br>`tele check .` |
| **`tele ui`** | Веб-интерфейс для эмулятора, журнала и SQLite | `tele ui .` или `tele ui bot.tl --port 9000` |
| **`tele stats`** | Просмотр статистики зарегистрированных пользователей и состояния SQLite базы данных | `tele stats bot.tl`<br>`tele stats .` |
| **`tele init`** | Генерация структуры нового модульного проекта | `tele init my_bot` |
| **`tele install`** | Установить зависимости из GitHub | `tele install org/lib@v1` или `tele install` |
| **`tele update`** | Обновить зависимости | `tele update` |
| **`tele list`** | Показать версии и SHA | `tele list` |
| **`tele uninstall`** | Удалить прямую зависимость | `tele uninstall org/lib` |
| **`tele format`** | Автоматическое форматирование кода `.tl` | `tele format bot.tl` |

---

## 3. Структура файлов и точки входа

TeleLang поддерживает как одиночные файлы (`bot.tl`), так и полноценные архитектуры проектов:
```
mybot/
├── main.tl              # Главная точка входа (токен, бот, импорты)
├── config.tl            # Настройки, константы
├── commands/            # Каждая команда в отдельном файле
│   ├── start.tl
│   ├── shop.tl
│   └── help.tl
├── handlers/            # Обработчики сообщений и событий
│   └── messages.tl
└── services/            # Базы данных и сервисы
    └── db.tl
```

При запуске `tele run .` или `tele dev mybot/` компилятор автоматически ищет точку входа в порядке:
1. `main.tl`
2. `bot.tl`
3. `app.tl`
4. Любой файл `.tl`, содержащий блок `bot "..."` или `userbot "..."`.

---

## 4. Декларации верхнего уровня

### `token`
Задаёт токен Telegram-бота напрямую в коде (также поддерживается чтение из `.env` или флага `--token`):
```telelang
token = "123456789:ABCdefGHIjklMNOpqrsTUVwxyz"
```

### `bot`
Объявляет имя и режим работы бота (polling или webhook):
```telelang
# Стандартный режим polling
bot "ShopBot"
```

Вместо polling можно выбрать webhook.
```telelang
# Режим Webhook
bot "WebhookBot" {
    mode = "webhook"
    webhook_url = "https://example.com/webhook"
    webhook_port = 8443
}
```

### `userbot`
Объявляет юзербота, работающего от имени реального аккаунта Telegram (MTProto / Telethon):
```telelang
userbot "WorkerUserbot" {
    api_id = 1234567
    api_hash = "abcdef0123456789abcdef0123456789"
    session = "sessions/user_account"
}
```

### `command`
Регистрирует команду бота с опциональной проверкой прав:
```telelang
# Обычная команда
command "/start" {
    send "Привет, {user.name}!"
}

# Доступна только админу (BOT_ADMIN_ID в .env)
command "/admin" only admin {
    send "Секретная панель."
}

# Доступна только роли
command "/ban" only role "moderator" {
    send "Панель модератора."
}
```

### `on message`
Обработчик любых входящих сообщений (текст, фото и т.д.):
```telelang
on message {
    if message.text == "пинг" {
        send "понг"
    }
}
```

### `function`
Пользовательские функции (поддерживают аргументы):
```telelang
function greet_user(greeting) {
    send "{greeting}, {user.name}!"
}

function show_catalog() {
    send "Каталог товаров пуст."
}
```

### `database`
Объявляет таблицу встроенной SQLite базы данных (`database/bot.db`):
```telelang
database users {
    coins: number
    rating: number
    city: text
}
```
Для баланса пользователя доступно поле `user.coins`.
```telelang
user.coins += 50
send "Ваш баланс: {user.coins} монет."
```

### `state`
Определяет шаг диалога в машине состояний (FSM):
```telelang
database users { city: text }
state wait_city {
    save user.city = message.text
    send "Ваш город {user.city} успешно сохранён!"
}
```

### `roles`
Объявляет роли пользователей в проекте:
```telelang
roles {
    moderator: ["kick", "ban", "mute"]
    support: ["tickets"]
}
```

### `api`
Объявляет клиент внешнего REST API:
```telelang
api weather {
    url = "https://api.open-meteo.com/v1/forecast"
}

command "/weather" {
    result = call weather with { latitude: "55.75", longitude: "37.62", current_weather: "true" }
    send "Температура: {result.current_weather.temperature}°C"
}
```

### `ai`
Подключает модель искусственного интеллекта:
```telelang
ai openai {
    model = "gpt-4o-mini"
    key = "OPENAI_API_KEY"
}

command "/ask" {
    stream reply from ai openai "{message.text}"
}
```

### `every` (планировщик)
Запуск задач по расписанию:
```telelang
every 10 minutes {
    broadcast "📢 Не забудьте забрать ежедневную награду!"
}

every 1 hours {
    log "Проверка состояния системы..."
}
```

### `antispam`
Встроенный рейт-лимитер от спама:
```telelang
antispam {
    limit = 5
    per = 10s
    action = "warn"  # "warn" предупреждает, "ignore" молча отбрасывает
}
```

### `locales`
Словарь переводов с выбором языка через второй аргумент t. По умолчанию используется ru.
```telelang
locales {
    ru {
        welcome = "Привет!"
        shop = "Магазин"
    }
    en {
        welcome = "Hello!"
        shop = "Shop"
    }
}

command "/start" {
    send t("welcome")
}
```

### `inline_query`
Обработка инлайн-запросов (когда бота вызывают через `@botname запрос`):
```telelang
inline_query {
    result article("Приветствие", "Привет от TeleLang!")
    result article("Справка", "Используйте команды /start и /menu")
}
```

### `import`
Импорт отдельных файлов и целых папок:
```telelang
# Импорт файла
import "services/db.tl" as db

# Импорт всех .tl файлов из директории (Auto-discovery)
import "commands/"
import "handlers/"
```

---

## 5. События и Хуки (Middlewares)

### `before_command` и `after_command`
Выполняются до и после каждой команды бота:
```telelang
before_command {
    log "Пользователь {user.id} вызвал команду: {message.text}"
}

after_command {
    log "Команда выполнена успешно."
}
```

### `on_error`
Глобальный перехватчик любых ошибок выполнения:
```telelang
on_error {
    send "Произошла непредвиденная ошибка. Мы уже разбираемся!"
    log "Ошибка в обработчике: {message.text}"
}
```

### `on_member_join` и `on_member_leave`
События входа и выхода участников из группы/канала:
```telelang
on_member_join {
    send "Добро пожаловать в группу, {user.name}!"
}

on_member_leave {
    send "Пользователь {user.name} покинул чат."
}
```

### `on_payment`
Срабатывает при успешной оплате (например, через Telegram Stars):
```telelang
on_payment {
    user.coins += 100
    send "Спасибо за покупку, {user.name}! Вам начислено 100 монет."
}
```

### `on_join_request`
Заявки на вступление в закрытый канал:
```telelang
on_join_request {
    approve
}
```

### `on_poll_answer`
Ответ пользователя в опросе:
```telelang
on_poll_answer {
    log "Пользователь {user.name} ответил в опросе."
}
```

### `on_checklist_task_done`
Парсер принимает объявление события. В текущем генераторе Python обработчик этого события не регистрируется.
```telelang
on_checklist_task_done {
    send "Отличная работа, пункт выполнен!"
}
```

---

## 6. Инструкции и действия (Statements)

Фрагменты с отдельными действиями помещайте внутрь обработчика `command` или `on message`.

### `send`, `send photo`, `video_note`, `document`
Отправка текста и медиа:
```telelang
send "Текстовое сообщение"
send photo "assets/logo.png" { caption = "Подпись к фото" }
send video_note "assets/circle.mp4"
send document "assets/report.pdf"
```

### `delete message`

Удаляет текущее сообщение внутри `command` или `on message`. В супергруппе для удаления чужих сообщений боту нужно право администратора `can_delete_messages`.

```telelang
on message {
    if message.text == "тестовый спам" {
        delete message
    }
}
```

### `ban user`

Блокирует автора текущего сообщения в группе. Внутри `command` целью будет отправитель команды.
Доступно также внутри `on message`. Для бота требуется право ограничивать участников.
Сообщения из личного чата и сообщения от имени канала пропускаются.

```telelang
on message {
    if user.id == 123456789 {
        ban user
    }
}
```

### `mute user for 30 minutes`

Запрещает автору текущего сообщения писать в супергруппе на указанное количество минут.
Доступно внутри `on message` и `command`. Боту нужно право ограничивать участников.
Длительность задаётся целым числом от 1 до 525600 минут (365 дней); ограничение снимает Telegram.

```telelang
on message {
    if message.text == "тестовый спам" {
        mute user for 30 minutes
    }
}
```

### `kick user`

Удаляет автора текущего сообщения из супергруппы. Участник может вернуться по приглашению.
Работает в `on message` и `command`. В команде целью будет её отправитель.
Для бота требуется право ограничивать участников.

### `pin message`

Закрепляет текущее сообщение без уведомления. Доступно внутри `command` и `on message`.
Например, бот может закреплять объявления одного организатора (замените ID на свой):

```telelang
on message {
    if user.id == 123456789 {
        if message.text == "Регистрация открыта" {
            pin message
        }
    }
}
```

В группе боту требуется право закреплять сообщения.

### `pin reply`

Чтобы закрепить объявление, организатор отвечает на него командой `/pin`.
Подставьте свой Telegram ID вместо `123456789`. Если исходное сообщение недоступно или команда отправлена отдельно, закреп пропускается.

```telelang
command "/pin" {
    if user.id == 123456789 {
        pin reply
    }
}
```

### `send_to`
Отправка сообщения в конкретный чат по ID:
```telelang
send_to 123456789 "Персональное уведомление"
```

### `broadcast`
Рассылка сообщения всем пользователям, зарегистрированным в базе данных `database`:
```telelang
broadcast "📢 Важное объявление для всех!"
```

### `buttons` (Inline кнопки и URL)
Блок кнопок под сообщением:
```telelang
function buy_item() { send "Заказ принят" }
function check_balance() { send user.coins }
command "/shop" {
send "Магазин"
buttons {
    "Купить" -> buy_item()
    "Баланс" -> check_balance()
    "Сайт" -> url("https://telegram.org")
}
}
```

### Кнопка Mini App

В личном чате с ботом `webapp("https://…")` открывает приложение с клавиатуры под полем ввода.
В одном блоке можно разместить несколько таких кнопок. Для URL и callback-кнопок используйте отдельное сообщение.

```telelang
command "/catalog" {
    send "Открыть каталог"
    buttons { "Каталог" -> webapp("https://example.com/catalog") }
}
```

### `on webapp_data`

Mini App, открытая кнопкой `webapp(...)`, может вызвать `Telegram.WebApp.sendData("catalog")`.
Бот получает исходную строку в переменной `webapp_data`. Данные приходят от клиента: проверяйте их перед выполнением действий.

```telelang
on webapp_data {
    if webapp_data == "catalog" {
        send "Каталог выбран"
    }
}
```

Для проверки в `tele test` введите `:webapp catalog`.

### `ask` и `save`
Запуск FSM-диалога:
```telelang
command "/ask_name" {
    ask "Введите ваше имя:"
    state step_name
}

state step_name {
    save user.name = message.text
    send "Записал: {user.name}"
}
```

### `react` и `remove_reaction`
Эмодзи-реакции на сообщения:
```telelang
react message with "👍"
remove_reaction message
```

### `send poll` и `send quiz`
Создание опросов и викторин:
```telelang
send poll "Ваш любимый язык?" {
    options = ["TeleLang", "Python", "Go"]
}

send quiz "Сколько бит в байте?" {
    options = ["4", "8", "16"]
    correct = 1
}
```

### `send checklist`
Требуется business_connection_id в конфигурации бота. В текущей версии генератор выводит задачи текстом с символами ⬜.
```telelang
bot "Tasks" { business_connection_id = "your-connection" }
command "/tasks" {
    send checklist "План запуска:" {
        task "Настроить бота"
        task "Загрузить базу"
        task "Запустить в Docker"
    }
}
```

### `send rich`
Форматированные информационные карточки:
```telelang
send rich {
    heading "Статистика сервера"
    paragraph "Все системы работают штатно."
    quote "Uptime: 99.9%"
    code "tele run ."
}
```

### `send_invoice`
Выставление счёта на оплату в звёздах Telegram Stars:
```telelang
send_invoice {
    title = "VIP Статус"
    description = "Доступ к премиум-функциям на 30 дней"
    price = 50 stars
}
```

### `stream reply from ai`
После получения полного ответа бот показывает его по частям, редактируя сообщение.
```telelang
stream reply from ai openai "Объясни квантовую физику простыми словами"
```

### `let`, `if / else`, присваивания и операции
```telelang
let x = 10
let name = "Иван"

user.coins += 15
user.coins -= 5

if user.coins >= 100 {
    send "Вы богаты!"
} else {
    if message.text contains "купить" {
        send "Недостаточно средств."
    }
}
```

### `log`
Вывод отладочной информации в консоль:
```telelang
log "Пользователь {user.name} нажал кнопку."
```

---

## 7. Контекстные переменные и операторы

| Переменная | Тип | Описание |
| :--- | :--- | :--- |
| `user.id` | `int` | Telegram ID пользователя |
| `user.name` | `string` | Полное имя пользователя |
| `user.username` | `string` | Юзернейм пользователя без `@` |
| `user.language` | `string` | Языковой код клиента (например, `ru`, `en`) |
| `user.is_premium`| `bool` | Наличие Telegram Premium |
| `user.<поле_бд>` | `number/text` | Поле для сохранения через `save`. При загрузке пользователя автоматически читается `coins` |
| `message.text` | `string` | Текст входящего сообщения |
| `message.id` | `int` | ID сообщения в чате |
| `message.photo`| `bool` | Содержит ли сообщение фотографию |
| `chat.id` | `int` | ID чата |
| `chat.type` | `string` | Тип чата (`private`, `group`, `supergroup`, `channel`) |

Операторы условий: `==`, `!=`, `>`, `<`, `>=`, `<=`, `contains`.
Интерполяция строк: `"Привет, {user.name}! Твой баланс: {user.coins}"`.

### Стандартные выражения

Стандартные выражения можно использовать в обработчиках и командах:

```telelang
command "/roll" {
    send random(1, 6)
    send time.now
}
on message {
    send message.text.lower
    send message.text.upper
    send message.text.length
}
```

Имя функции `random` зарезервировано. Она принимает две целые границы. Обе границы `random` включены. Свойства строк пишутся без скобок и поддерживают цепочки.
`.length` считает кодовые точки Unicode. `time.now` возвращает целое число секунд Unix.

---

## 8. Docker & Деплой (`tele docker`)

Чтобы задеплоить проект на любой сервер или VPS, выполните:
```bash
tele docker .
```
TeleLang автоматически создаст в проекте:
1. **`Dockerfile`** — оптимизированный образ Python 3.12-slim с предустановленными зависимостями.
2. **`docker-compose.yml`** — готовый сценарий с перезапуском и сохранением базы данных `database/`.
3. **`.dockerignore`** — исключение .env, сеансов, базы и временных файлов.
4. **`.tele-runtime.zip`** — копия установленного компилятора. Запустите `tele install` перед сборкой образа, если есть зависимости. Переносите на сервер и этот архив, и `.telepackages/`, либо создайте их там заново. Для Compose подготовьте локальный `.env` с BOT_TOKEN.

Запуск на сервере:
```bash
docker compose up -d --build
```

---

## 9. Сборка в чистый Python (`tele build`)

Если требуется получить независимый Python-проект:
```bash
tele build mybot/
```
Создаётся зеркальная директория **`mybot_py/`**:
- `main.py` — создание `Bot`, `Dispatcher`, подключение роутеров.
- `commands/`, `handlers/`, `services/` с файлами `aiogram.Router` и `__init__.py`.
- `requirements.txt` (`aiogram>=3.0.0`, `aiosqlite`, `python-dotenv`).
- `README.md`.

В каталог сборки записывается локальный `.env` с токеном. Не публикуйте этот файл. Запуск без установленного TeleLang:
```bash
cd mybot_py
pip install -r requirements.txt
python main.py
```

---

## 10. Локальное тестирование без сети (`tele test`)

Интерактивный локальный симулятор диалога прямо в терминале:
```bash
tele test main.tl
```
Введите обычный текст или команду, например `/start`. Эмулятор показывает ответы, кнопки
и действия модерации в терминале. Для проверки ответа на сообщение введите `:reply /pin`,
для имитации данных из Mini App используйте `:webapp catalog`.

## 11. Пакеты GitHub

В корне проекта выполните `tele install tapochiek/telelang`. В `bot.tl` подключите пример из этого репозитория и проверьте команду `/hello` через `tele test .`:

```telelang
bot "Example"
import "pkg:tapochiek/telelang/examples/hello_package/main.tl"
command "/welcome" { greet(user.name) }
```

Чтобы опубликовать свой пакет, поместите [пример модуля](examples/hello_package/main.tl) в корень публичного репозитория как `main.tl`. Тогда достаточно `import "pkg:owner/repository"`. Внутри пакета доступны относительные импорты и другие установленные пакеты. Проверяйте исходники перед запуском бота. Установка не запускает код и извлекает только файлы `.tl` и корневой `tele.json`.

```bash
tele install owner/repository@v1.2.0
tele list
tele update
tele uninstall owner/repository
```

Версия — точный тег, ветка или SHA без пробелов и слешей. По умолчанию используется HEAD. Менеджер создаёт `tele.json` и фиксирует коммиты и SHA-256 исходников в `tele.lock`. Сохраните оба файла в Git. Пример манифеста проекта или пакета:

```json
{"dependencies": {"owner/repository": "v1.2.0"}}
```

После клонирования выполните `tele install`. С неизменённым локальным кэшем повторная установка работает без сети. Команда `tele update` заново разрешает ссылки, сохраняя указанные версии. Для перехода на другой тег укажите его в `tele install`. Если нужны две разные версии одной зависимости, установка прерывается до замены файлов. Не редактируйте `.telepackages/` вручную. При модульной сборке зависимости объединяются в `tele_packages.py`.

Поддерживаются до 64 пакетов, архивы до 16 МиБ и 4000 элементов, распакованный объём до 32 МиБ на архив и до 64 МиБ установленных исходников. Используется публичный API GitHub с его ограничениями частоты запросов.

## 12. Локальная панель разработки

```bash
tele ui .
tele ui bot.tl --port 9000
tele ui examples/10_ui.tl --port 0 --no-browser
```

По умолчанию браузер откроется автоматически на 127.0.0.1, порт 8765. Порт 0 выбирает свободный порт. При запуске с `--no-browser` откройте ссылку из терминала самостоятельно. Она содержит ключ сеанса. Не передавайте ссылку другим людям. Для остановки нажмите Ctrl+C.

В [демонстрационном боте](examples/10_ui.tl) отправьте `/start` и нажмите «Мой профиль». Для `/pin` выберите режим «Ответ». Команды `/mute` и `/clean` покажут действие модератора. После `/shop` нажмите «Магазин» и отправьте строку в режиме WebApp. URL выводится для проверки, внешний сайт не открывается.

Панель использует движок `tele test`. Она не подключается к Telegram, не выполняет реальные запросы внешних сервисов и не меняет данные бота. Журнал последних 200 событий эмулятора, включая `log`, обновляется раз в секунду. Изменения загруженных модулей проверяются автоматически. После исправления импорта нажмите «Пересобрать». Ошибки компиляции и выполнения видны в панели. Для безопасности импорты ограничены файлами .tl внутри проекта.

Вкладка «База данных» читает существующую `database/bot.db` рядом с точкой входа. Выберите таблицу, раскройте её структуру, найдите подстроку по всем полям или по одному столбцу. На странице 25 записей. Двоичные поля обозначены как BLOB, текст сокращается до 1024 символов. Запросы на изменение данных отсутствуют. Переключатель темы находится в верхнем правом углу.
