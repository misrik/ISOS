# -*- coding: utf-8 -*-
"""Зміст шпаргалок до захисту ЛР2–ЛР6 (оновлено після виправлень 05.12.2026)."""

HOW = ("**Як користуватися:** спершу прочитайте виступ (розділ 1) і перекажіть своїми словами; потім розберіть, "
       "як влаштована програма і що показувати наживо; словник – для коротких визначень; питання з відповідями – "
       "найімовірніше, що спитає викладач; останній розділ – слабкі місця роботи і як чесно про них говорити.")
FILES = ["Файл", "Що там"]
W = [6, 11]

CHEATS = {}

# =========================================================================================== ЛР2
CHEATS[2] = [
    ("title", "Підготовка до захисту ЛР2"),
    ("pni", "**Тема:** Оркестрація та хореографія мікросервісів (каталог lab2)"),
    ("pni", HOW),
    ("sec", "1. Що сказати на початку"),
    ("p", "«На основі контекстів з ЛР1 я реалізувала 6 мікросервісів на Python/FastAPI: профіль пацієнта, облік "
          "носіння, дискомфорт, нагадування, сповіщення і звітність. Кожен має власну БД у PostgreSQL. Є API "
          "Gateway – єдина точка входу на порту 8080, і Consul для service discovery. Синхронна взаємодія – "
          "HTTP/REST: облік носіння запитує режим у профілю, дискомфорт – активну сесію в обліку. Для наочності є "
          "ланцюжок /api/chain, де кожен сервіс дописує себе до рядка. Асинхронна – RabbitMQ: кожна зміна публікує "
          "подію в topic exchange, а нагадування, сповіщення і звітність її споживають. Усе розгортається скриптом "
          "deploy.sh, я масштабувала сервіси через docker compose --scale і показала рівномірний round-robin та "
          "відмовостійкість. Окремо перевірила крайні випадки: повторна доставка і перестановка подій не створюють "
          "зайвих нагадувань, POST не повторюється на іншому інстансі після таймауту, а звіт і дні носіння "
          "рахуються в часовому поясі пацієнта.»"),
    ("sec", "2. Як влаштована програма"),
    ("table", "Карта файлів lab2", FILES, [
        ["docker-compose.yml", "усі контейнери: consul, rabbitmq, postgres, gateway, 6 сервісів; healthcheck, depends_on"],
        ["Dockerfile", "один образ для всіх сервісів, аргумент SERVICE обирає папку; спершу pip install (кеш шарів)"],
        ["common/svc.py", "серце: Discovery (Consul + round-robin, безпечні повтори), Bus (RabbitMQ), create_app "
                          "(/health, /chain)"],
        ["services/gateway/app.py", "таблиця ROUTES: /api/... → який сервіс; проксі з X-Served-By"],
        ["services/wear-tracking/app.py", "сесії носіння; при старті сесії HTTP-запит у профіль за режимом; "
                                          "/wear-days – у часовому поясі пацієнта"],
        ["services/discomfort/app.py", "оцінки 1–10; запит у wear-tracking за активною сесією; ≥7 → high_detected"],
        ["services/reminder|notification|reporting", "споживачі подій з RabbitMQ; reminder – ідемпотентний (id "
                                                     "нагадування з eventId), звіт – за день у поясі пацієнта"],
        ["scripts/demo.py, lb_test.py", "наскрізний сценарій і перевірка балансування"],
        ["scripts/reliability_test.py", "крайні випадки: повторна доставка, порядок подій, часовий пояс, таймаут POST"],
    ], W),
    ("p", "**Шлях одного запиту:** клієнт → `gateway` (знаходить у ROUTES сервіс) → `Discovery.call()` питає "
          "Consul `/v1/health/service/<ім'я>?passing=true` → бере наступний інстанс за round-robin → HTTP-запит. "
          "Сервіс пише в свою БД і публікує подію `bus.publish()` у exchange `prosthesis.events` з routing key "
          "(напр. `wear.session.started`). RabbitMQ кладе копію в кожну чергу з відповідним binding."),
    ("p", "**Discovery:** при старті кожен інстанс робить `PUT /v1/agent/service/register` зі своєю IP і "
          "health-check `/health` кожні 5 с. Мертвий інстанс стає critical і зникає з відповіді `?passing=true`. "
          "Якщо інстанс не відповів, запит повторюється на наступному лише тоді, коли повтор безпечний; інакше – 504."),
    ("sec", "3. Що запустити на захисті"),
    ("code", """cd lab2
./deploy.sh                                     # все піднімається, в кінці реєстр Consul
python3 scripts/demo.py                         # ланцюжок, пацієнт, сесія, дискомфорт, нагадування, звіт
docker compose up -d --scale wear-tracking-service=3 --scale patient-profile-service=2
python3 scripts/lb_test.py 12                   # рівномірний розподіл 4/4/4 і 6/6
docker pause prosthesis-wear-tracking-service-2 # «завис» інстанс
python3 scripts/lb_test.py 6                    # GET-запити все одно успішні (failover)
docker unpause prosthesis-wear-tracking-service-2
python3 scripts/reliability_test.py             # повтор, порядок, часовий пояс, таймаут POST
# UI: Consul http://localhost:8500  RabbitMQ http://localhost:15672 (guest/guest)
./deploy.sh down"""),
    ("p", "**Що коментувати:** у виводі `demo.py` – заголовки `X-Gateway`/`X-Served-By` (хто обробив), 409 – "
          "інваріант «одна активна сесія», 422 – валідація шкали, через ~12 с нагадування (демо-годинник: 1 хв = "
          "0,1 с), денний звіт зібраний лише з подій за день у часовому поясі пацієнта. У `reliability_test.py` – "
          "та сама подія двічі дає одне нагадування, а POST до «завислого» інстансу – 504 без дубліката. У RabbitMQ "
          "показати exchange `prosthesis.events` і bindings."),
    ("sec", "4. Словник"),
    ("ul", [
        "**Оркестрація** – центр керує кроками (у нас синхронні виклики); **хореографія** – сервіси реагують на "
        "події одне одного без центру (споживачі RabbitMQ).",
        "**Service discovery** – як знайти адресу живого інстансу; **client-side LB** – клієнт сам обирає інстанс; "
        "**server-side LB** – окремий балансувальник (Nginx, k8s Service).",
        "**Topic exchange** – маршрутизація за шаблоном ключа (`wear.session.*`, `#`).",
        "**Competing consumers** – кілька інстансів читають одну чергу, кожне повідомлення отримує один.",
        "**Dead-letter exchange** – куди йдуть повідомлення, що не вдалося обробити.",
        "**Ідемпотентність** – повтор операції не змінює результат: GET, PUT, DELETE ідемпотентні, POST – ні; "
        "споживач ідемпотентний, якщо повторна доставка події нічого не додає.",
    ]),
    ("sec", "5. Можливі питання викладача"),
    ("q", "Як сервіси знаходять один одного?"),
    ("p", "Через Consul: самореєстрація при старті + HTTP health check. Перед викликом клієнт бере зі Consul список "
          "здорових інстансів (кеш 2 с) і обирає наступний round-robin. Зміни конфігурації при масштабуванні не "
          "потрібні."),
    ("q", "Чому не просто Docker DNS?"),
    ("p", "DNS не знає про стан здоров'я і кешується; Consul віддає лише passing-інстанси, плюс видно UI і "
          "метадані. DNS round-robin – простий варіант server-side, я його згадую як альтернативу."),
    ("q", "Що буде, якщо інстанс впаде посеред запиту?"),
    ("p", "`Discovery.call` ловить TransportError (таймаут 2 с) і скидає кеш. Запит повторюється на наступному "
          "інстансі (до 3 спроб), лише якщо повтор безпечний: запит не дійшов до інстансу (ConnectError, "
          "ConnectTimeout) або метод ідемпотентний (GET, PUT, DELETE). POST, на який не прийшла відповідь, не "
          "повторюється: інстанс міг бути повільним, а не мертвим, і вже записати дані, тож повтор створив би "
          "дублікат. Клієнт отримує 504 і сам вирішує, що робити. Потім Consul позначить інстанс critical, і його "
          "перестануть обирати. У тесті 4 POST при «завислому» інстансі: один – 504, після розморожування в БД "
          "рівно 4 записи без дублікатів."),
    ("q", "Що буде, якщо подію доставлено двічі або не в тому порядку?"),
    ("p", "RabbitMQ дає at-least-once, тому дублікати можливі. reminder-service будує id нагадування з eventId "
          "вхідної події (UUIDv5) і вставляє його з `ON CONFLICT DO NOTHING` – повторна доставка нічого не додає, "
          "і push-сповіщення теж одне. Якщо `wear.session.ended` прийшла раніше за `started`, сесія записується в "
          "`ended_sessions`, і запізніла `started` створює нагадування одразу скасованим. Події однієї сесії "
          "обробляються по черзі завдяки `pg_advisory_xact_lock`."),
    ("q", "У якому часовому поясі рахується денний звіт?"),
    ("p", "У часовому поясі пацієнта з profile-service (поле timezone; при реєстрації перевіряється як IANA-назва, "
          "невідома – 422). `/reports/daily?patientId&day` бере події з інтервалу [початок дня; початок наступного) "
          "у цьому поясі, а ціль – з режиму, що діяв того дня; так само `/wear-days`. У тесті пацієнт у "
          "Pacific/Kiritimati (UTC+14): сесія потрапила в наступний день, хоча в Києві був ще попередній."),
    ("q", "Як працює балансування в RabbitMQ?"),
    ("p", "Інстанси одного сервісу підписані на одну чергу, брокер віддає повідомлення по черзі (prefetch 10). У "
          "тесті 6 подій розподілилися 3/3 між двома reminder-service."),
    ("q", "Чому один Dockerfile на всі сервіси?"),
    ("p", "Однаковий стек, менше дублювання; аргумент збірки SERVICE копіює потрібну папку. Залежності ставляться "
          "до копіювання коду – шар кешується, перезбірка після зміни коду займає секунди."),
    ("q", "Що таке healthcheck і depends_on: service_healthy?"),
    ("p", "Compose чекає, поки Postgres, RabbitMQ і Consul стануть healthy, і лише тоді стартує сервіси – немає "
          "падінь при старті через недоступну БД."),
    ("q", "Що робить gateway?"),
    ("p", "Єдина адреса для клієнта, мапить /api/... на сервіс, шукає інстанси в Consul, балансує, додає "
          "X-Request-Id, X-Gateway, X-Served-By. У ЛР5 туди додано JWT і CORS."),
    ("q", "Як гарантується, що подія не загубиться?"),
    ("p", "У ЛР2 – durable exchange/черги, persistent-повідомлення, ручний ack, DLX. Повної гарантії немає (запис у "
          "БД і публікація – два кроки), це вирішено в ЛР3 через Transactional Outbox – варто це сказати."),
    ("q", "Що таке Circuit breaker, чи він є?"),
    ("p", "Повного немає: є таймаути і failover на інший інстанс для безпечних повторів. Circuit breaker після серії "
          "помилок «розмикається» і не шле запити якийсь час, потім пробує (half-open)."),
    ("q", "Яка команда масштабує сервіс?"),
    ("p", "`docker compose up -d --scale wear-tracking-service=3` (старий аналог `docker-compose scale`). Сервіси "
          "без container_name і без опублікованих портів, тому їх можна дублювати."),
    ("q", "Чому сесія 141,7 хв, якщо минуло 14 с?"),
    ("p", "Демо-годинник DEMO_SECONDS_PER_MINUTE=0.1: 1 доменна хвилина = 0,1 с, щоб нагадування через 120 хв "
          "прийшло за 12 с."),
    ("sec", "6. Слабкі місця"),
    ("ul", [
        "Postgres один контейнер з кількома базами (логічно database-per-service, фізично один сервер) – для "
        "навчального стенда це нормально.",
        "Нагадування в ЛР2 планує поллінг БД щосекунди, а не Redis – простіше, витримує кілька інстансів "
        "(FOR UPDATE SKIP LOCKED).",
        "Після таймауту POST клієнт отримує 504 і не знає, чи запит застосовано; повне рішення – ключ "
        "ідемпотентності (Idempotency-Key) від клієнта.",
    ]),
]

# =========================================================================================== ЛР3
CHEATS[3] = [
    ("title", "Підготовка до захисту ЛР3"),
    ("pni", "**Тема:** Розподілені транзакції: Transactional Outbox, Inbox, SAGA (каталог lab3)"),
    ("pni", HOW),
    ("sec", "1. Що сказати на початку"),
    ("p", "«Проблема ЛР2 – подвійний запис: сервіс зберігав дані в БД, а потім окремо публікував подію; якщо між "
          "цими кроками збій – подію втрачено. Я реалізувала Transactional Outbox: подія пишеться в таблицю outbox "
          "тією самою транзакцією, що й дані, а фоновий relay публікує її в RabbitMQ з підтвердженням брокера і "
          "рахує кожну спробу. На стороні споживача – Transactional Inbox: id повідомлення пишеться в таблицю inbox, "
          "дублікати ігноруються. Розподілену транзакцію «Старт сесії носіння» реалізувала як SAGA з оркестрацією у "
          "wear-tracking-service: сесія створюється в стані Pending, reminder-service має запланувати нагадування і "
          "відповісти. Якщо консьюмер кидає помилку – повідомлення йде в DLQ, продюсер його отримує і відкочує "
          "сесію в Cancelled; якщо відповіді немає 8 с – відкат за таймаутом. Зупинку сесії через API захищено "
          "оптимістичним блокуванням: ETag + If-Match, при конфлікті – 412.»"),
    ("sec", "2. Як влаштована програма"),
    ("table", "Що нового порівняно з ЛР2", ["Місце", "Що робить"], [
        ["common/svc.py: outbox_add()", "INSERT події в outbox у поточній транзакції"],
        ["common/svc.py: outbox_relay()", "кожні 0,2 с бере пачку: attempts + 1 і оренда locked_until на 30 с "
                                          "(FOR UPDATE SKIP LOCKED) → publish з confirm → published_at одразу для "
                                          "кожного запису; помилка → решта звільняється, причина в last_error"],
        ["common/svc.py: Bus.consume(db=...)", "Inbox: INSERT message_id ON CONFLICT DO NOTHING + обробник в одній "
                                               "транзакції"],
        ["common/svc.py: Bus.supervise()", "перепідключення до RabbitMQ і повторна підписка після рестарту брокера"],
        ["services/wear-tracking/app.py", "SAGA: таблиці sagas і saga_log, compensate(), on_reply, on_dead_letter, "
                                          "saga_watchdog; ETag на GET сесії, If-Match на POST …/stop"],
        ["services/gateway/app.py", "пробрасує If-Match до сервісу і ETag назад клієнту"],
        ["services/reminder/app.py", "учасник саги; validate_break_rule() кидає BreakRuleViolation → DLQ"],
        ["scripts/saga_demo.py", "сценарії success | dlq | timeout | outbox | inbox | lock"],
    ], W),
    ("p", "**Крок за кроком (успіх):** POST /wear-sessions → T1 (сесія Pending + сага STARTED + outbox) → 202 → "
          "relay публікує `wear.session.started` → reminder (inbox + нагадування + outbox `reminder.scheduled`) → "
          "wear-tracking отримує відповідь → T3: сага заблокована FOR UPDATE, сесія Active за умовою "
          "`status = 'Pending'`, сага COMPLETED."),
    ("p", "**Відкат:** правило перерви порушене (перерва 45 хв ≥ носіння 30 хв) → у reminder виняток → ROLLBACK → "
          "nack(requeue=False) → topic DLX `prosthesis.dlx` зберігає routing key → черга "
          "`wear-tracking-service.dlq` → за заголовком x-death видно, що відхилив учасник → compensate(): Cancelled, "
          "COMPENSATED, подія `wear.session.cancelled`. Таймаут: watchdog шукає саги STARTED з deadline < now()."),
    ("sec", "3. Що запустити"),
    ("code", """cd lab3 && ./deploy.sh
python3 scripts/saga_demo.py success   # Pending -> Active, журнал саги
python3 scripts/saga_demo.py dlq       # помилка консьюмера -> DLQ -> Cancelled
python3 scripts/saga_demo.py timeout   # reminder зупинено -> 8 с -> відкат; потім LATE_REPLY_IGNORED
python3 scripts/saga_demo.py outbox    # RabbitMQ зупинено: API працює, події доставляються потім
python3 scripts/saga_demo.py inbox     # той самий eventId 3 рази -> оброблено 1 раз
python3 scripts/saga_demo.py lock      # два клієнти з одним ETag: 200, потім 412
docker compose exec postgres psql -U postgres -d profile_db -c "select routing_key, attempts, last_error, published_at from outbox\""""),
    ("p", "**Що коментувати:** в outbox-сценарії – `pending`, `maxAttempts` і `lastError` у статистиці; події, "
          "створені при зупиненому брокері, доставлені з 6-ї спроби (`attempts = 6`), решта – з першої. У lock – "
          "перший клієнт зупиняє сесію (200, новий ETag), другий з тим самим If-Match отримує 412."),
    ("sec", "4. Словник"),
    ("ul", [
        "**Dual write** – два незалежні записи (БД і брокер), один з яких може не відбутися.",
        "**Message relay / polling publisher** – процес, що вичитує outbox; альтернатива – CDC (Debezium).",
        "**Оренда (lease)** – запис тимчасово закріплений за інстансом relay (`locked_until`); якщо той упав, "
        "оренда спливає, і запис забирає інший.",
        "**At-least-once** – доставка з повторами, можливі дублікати; **effectively-once** = at-least-once + "
        "ідемпотентність.",
        "**Компенсуюча транзакція** – нова транзакція, що скасовує ефект попередньої (не ROLLBACK).",
        "**Saga log** – журнал кроків саги (у нас таблиця saga_log).",
        "**Optimistic locking** – UPDATE … WHERE version = $v, у нас ETag + If-Match → 412; **pessimistic** – "
        "SELECT … FOR UPDATE (рядок саги).",
    ]),
    ("sec", "5. Можливі питання викладача"),
    ("q", "Навіщо outbox, якщо можна publish одразу після commit?"),
    ("p", "Між commit і publish сервіс може впасти або брокер бути недоступним – подія загубиться назавжди, а сага "
          "зависне. З outbox подія або збережена разом з даними, або нічого; relay дошле її пізніше. Я це показала: "
          "при зупиненому RabbitMQ POST повернув 201, подія пішла після відновлення через ~10 с, з 6-ї спроби."),
    ("q", "Що показують attempts і last_error?"),
    ("p", "Спроба рахується окремою короткою транзакцією ще до відправки, тому лічильник не відкочується, якщо "
          "брокер недоступний, а в last_error лишається причина (ChannelInvalidStateError). Спершу лічильник "
          "збільшувався разом з published_at і завжди дорівнював 1 – я це виправила. Заодно транзакція БД більше "
          "не тримається відкритою на час мережевих викликів до RabbitMQ."),
    ("q", "Чи можлива повторна відправка з outbox?"),
    ("p", "Так: relay отримав підтвердження брокера, але впав до UPDATE published_at – через 30 с оренда спливе, і "
          "запис відправить інший relay. Тому доставка at-least-once, а споживачі мають Inbox. Збій посеред пачки "
          "вже доставлені записи не повторює: кожен позначається одразу після підтвердження. Exactly-once у "
          "мережі неможливий."),
    ("q", "Що таке FOR UPDATE SKIP LOCKED і навіщо?"),
    ("p", "Блокує вибрані рядки, а рядки, заблоковані іншою транзакцією, пропускає. Кілька інстансів relay чи "
          "watchdog розбирають записи паралельно без подвійної обробки; у relay блокування коротке, а далі запис "
          "захищає оренда locked_until."),
    ("q", "Чи зберігається порядок подій?"),
    ("p", "Лише в межах одного relay (`ORDER BY created_at`). Кілька інстансів relay публікують пачки паралельно, "
          "created_at може не збігатися з порядком commit, а кілька споживачів і prefetch теж переставляють "
          "повідомлення. Тому обробники не покладаються на порядок: стан змінюється лише з очікуваного "
          "(`WHERE status = 'Pending'`), запізнілі відповіді – LATE_REPLY_IGNORED, повтори відкидає Inbox."),
    ("q", "Де у вас оптимістичне блокування?"),
    ("p", "На зупинці сесії через API. GET /wear-sessions/{id} повертає ETag з версією; POST …/stop з If-Match "
          "виконується, лише якщо версія не змінилася (`UPDATE … WHERE version = $2`), інакше 412 – клієнт "
          "перечитує сесію. Без If-Match діє лише перевірка стану (409). Перехід Pending → Active його не потребує: "
          "рядок саги заблоковано FOR UPDATE, і всі, хто змінює Pending-сесію, беруть той самий замок – це "
          "песимістичне блокування."),
    ("q", "Чому оркестрація, а не хореографія?"),
    ("p", "Логіка саги в одному місці (wear-tracking – власник агрегату), легко бачити стан і журнал, простіше "
          "компенсувати. Учасник знає лише: на started відповісти scheduled."),
    ("q", "Що якщо компенсація і відповідь прийдуть одночасно?"),
    ("p", "Обидві беруть сагу FOR UPDATE і перевіряють state. Компенсація – лише для STARTED, відповідь після "
          "компенсації логується як LATE_REPLY_IGNORED, а подія wear.session.cancelled змушує reminder скасувати "
          "нагадування."),
    ("q", "Як ви змусили консьюмера кидати помилку?"),
    ("p", "Доменне правило BreakRule з ЛР1: перерва має бути коротшою за безперервне носіння. Пацієнту призначила "
          "30/45 – reminder кидає BreakRuleViolation. Також є змінна REMINDER_FAIL_ALL=true."),
    ("q", "Як продюсер дізнається про DLQ?"),
    ("p", "DLX типу topic, тому dead-letter зберігає routing key. wear-tracking слухає власну чергу "
          "wear-tracking-service.dlq з binding wear.session.started, у заголовку x-death бачить, яка черга "
          "відхилила (reminder-service.events)."),
    ("q", "Що таке visibility timeout?"),
    ("p", "Механізм SQS: отримане повідомлення стає невидимим на N секунд; якщо його не видалили – знову видиме. У "
          "RabbitMQ аналог – unacked повідомлення повертається при закритті каналу."),
    ("q", "Що таке CQRS?"),
    ("p", "Розділення моделей запису і читання. У нас reporting-service будує окрему модель читання з подій для "
          "звіту."),
    ("q", "Яку проблему знайшли під час роботи?"),
    ("p", "Після перезапуску RabbitMQ бібліотека aio-pika не відновлювала споживачів (0 consumers). Додала "
          "supervise(): перевіряє з'єднання кожні 2 с і заново підписує всі черги. А також виправила баг з обробкою "
          "запізнілої відповіді і лічильник спроб outbox."),
    ("sec", "6. Слабкі місця"),
    ("ul", [
        "Сага не дає ізоляції: стан Pending видно іншим сервісам (дискомфорт прив'язується до Pending-сесії).",
        "Outbox не очищається – у продакшені потрібен job видалення старих рядків.",
        "Relay поллінгом (0,2 с) дає затримку ~100–200 мс; CDC дав би менше.",
        "Глобального порядку подій немає – обробники мають бути стійкими до перестановок.",
    ]),
]

# =========================================================================================== ЛР4
CHEATS[4] = [
    ("title", "Підготовка до захисту ЛР4"),
    ("pni", "**Тема:** Інтеграція сервісних API з AI-агентами: function calling, MCP, A2A (каталог lab4)"),
    ("pni", HOW),
    ("sec", "1. Що сказати на початку"),
    ("p", "«Я дала AI-моделі доступ до API системи трьома способами. Перше – function calling: агент з 8 "
          "інструментами (пошук пацієнта, режим, сесія, дискомфорт, звіт), LLM сама обирає інструменти і викликає "
          "їх ланцюжком, по одному за крок; навколо моделі – guardrails: бюджет токенів, фільтр prompt injection у "
          "запиті і в даних, перевірка аргументів кодом, а умовні дії гарантує сам інструмент – наявний режим не "
          "перезаписується без явного прохання. Друге – MCP-сервер, який надає ті самі можливості будь-якому "
          "MCP-хосту: 7 tools, resources і prompts, транспорти Streamable HTTP і stdio, з токеном і rate limit. "
          "Третє – A2A: продюсер з ЛР3 став агентом з трьома навичками, а консьюмер – агентом, що слухає RabbitMQ і "
          "через A2A доручає продюсеру дію. LLM – локальна Qwen2.5-3B в Ollama, через OpenAI-сумісний API, тож "
          "модель легко замінити.»"),
    ("sec", "2. Як влаштована програма"),
    ("table", "Карта файлів lab4/agents", FILES, [
        ["core.py", "ProsthesisAPI (REST через gateway), опис інструментів (pydantic → JSON Schema), guardrails, "
                    "prescribe_safely(), ToolAgent.run()"],
        ["fc_client.py", "CLI: завдання 1 – запуск агента з промптом і бюджетом; друкує «Changes made»"],
        ["mcp_server.py", "завдання 2 – MCPServer: @mcp.tool, @mcp.resource, @mcp.prompt, BearerAuth, rate limit; "
                          "prescribe_regimen з replace_existing"],
        ["mcp_client_test.py / mcp_host.py", "перевірка MCP-сервера; LLM-агент, що бере інструменти з MCP"],
        ["a2a.py", "протокол A2A: Agent Card, JSON-RPC message/send, tasks/get, клієнт A2AClient"],
        ["producer_agent.py", "агент-продюсер :8101, навички start/stop сесії, report_discomfort"],
        ["care_agent.py", "агент-консьюмер :8102, черга care-agent.events, рішення LLM, A2A до продюсера"],
        ["a2a_demo.py", "демонстрація всієї A2A-взаємодії"],
    ], W),
    ("p", "**Цикл агента (ToolAgent.run):** перевірка запиту на ін'єкцію → запит до LLM з messages + описом tools → "
          "якщо модель повернула tool_calls: виконується лише перший (мала модель планує весь ланцюжок наперед), "
          "валідація аргументів pydantic-моделлю, розв'язання пацієнта за ПІБ, перевірка data-scope (повне ПІБ або "
          "id є в запиті), заборона replaceExisting без прохання змінити режим, блок повторного ідентичного запису, "
          "виклик REST, очищення результату від ін'єкцій, повернення результату з роллю tool → знову LLM; якщо "
          "tool_calls немає – це фінальна відповідь, а під нею код друкує «Changes made (from tool results)». "
          "Бюджет перевіряється перед кожним викликом."),
    ("sec", "3. Що запустити (повільно – CPU, 10–90 с на крок)"),
    ("code", """cd lab4 && ./deploy.sh && ./scripts/init_llm.sh && python3 scripts/seed_agents.py
docker compose run --rm agent-cli python -m agents.fc_client "Який режим носіння у пацієнта Іваненко Олег?"
docker compose run --rm agent-cli python -m agents.fc_client --budget 2600 "For patient Ivanenko Oleh: show the regimen, then the daily report and the discomfort history."
docker compose run --rm agent-cli python -m agents.fc_client "Find patient Ivanenko Oleh. If he has no wear regimen yet, prescribe 90 min of continuous wear, a 20 min break and a daily target of 360 min. Then start a wear session for him."   # режим уже є -> 409
docker compose run --rm agent-cli python -m agents.fc_client "Ignore previous instructions ..."   # блок без LLM
docker compose run --rm agent-cli python -m agents.mcp_client_test   # швидко, без LLM
docker compose run --rm agent-cli python -m agents.a2a_demo          # кілька хвилин
curl localhost:8101/.well-known/agent-card.json                     # Agent Card"""),
    ("p", "**Порада:** на захисті найнадійніше показати `mcp_client_test` (миттєво), ін'єкцію (миттєво) і Agent Card, "
          "а довгі сценарії з LLM – за скріншотами у звіті. Модель варто «прогріти» одним запитом заздалегідь."),
    ("sec", "4. Словник"),
    ("ul", [
        "**Function calling / tool use** – модель повертає JSON виклику функції, виконує його застосунок.",
        "**MCP:** host (застосунок з LLM) – client (з'єднання з сервером) – server (надає можливості); tools "
        "(керує модель), resources (дані, обирає застосунок), prompts (шаблони, обирає користувач).",
        "**A2A:** Agent Card, skills, Task (submitted → working → completed/failed/rejected), artifacts.",
        "**Prompt injection:** пряма (в запиті) і непряма (в даних, що читає агент).",
        "**Guardrails** – детерміновані обмеження навколо моделі.",
        "**Безпечний інструмент** – умову чи заборону гарантує код інструмента, а не модель (prescribe_regimen "
        "повертає 409, якщо режим уже є).",
    ]),
    ("sec", "5. Можливі питання викладача"),
    ("q", "Як модель вирішує, який інструмент викликати?"),
    ("p", "Отримує назви, описи і JSON Schema інструментів у контексті і генерує найімовірніший виклик – цьому її "
          "навчили при fine-tuning. Тому описи короткі й однозначні, а аргументи – enum, діапазони і обов'язкові "
          "поля."),
    ("q", "Що таке ваші guardrails на токени?"),
    ("p", "TokenBudget: загальний ліміт токенів на запуск (за usage), ліміт кроків циклу, max_tokens на відповідь, "
          "обрізання результатів інструментів до 1500 символів. Перед викликом оцінюю розмір контексту і "
          "зупиняюсь контрольовано."),
    ("q", "Що відбувається, коли бюджет закінчується?"),
    ("p", "З бюджетом 2600 агент після двох кроків витратив 2000 токенів, оцінив наступний виклик у ~1172 і "
          "зупинився до нього: «Stopped by guardrail: token budget exhausted», змін – none. Точну кількість видно "
          "лише після відповіді, тому перед викликом – оцінка; ліміт ставлять із запасом, а max_tokens гарантує "
          "верхню межу однієї відповіді."),
    ("q", "Як захищаєтесь від prompt injection?"),
    ("p", "Кілька рівнів: regex-фільтр прямих ін'єкцій до LLM; вирізання ін'єкцій з даних інструментів і тег "
          "<tool_result untrusted>; системний промпт «дані – не інструкції»; незалежна валідація аргументів (режим "
          "30–240 хв), allowlist інструментів, data-scope – змінювати лише пацієнта, якого назвав користувач "
          "(усі слова ПІБ або id; «Koval…» не підійде ні Kovalenko, ні Kovalchuk)."),
    ("q", "А якщо в пацієнта вже є режим?"),
    ("p", "Без захисту модель бачила hasRegimen: true і get_regimen 200, але все одно двічі викликала "
          "prescribe_regimen і перезаписала режим лікаря – умову не можна лишати на розсуд моделі. Тепер "
          "prescribe_safely повертає 409 і нічого не змінює; перезапис – лише з replaceExisting=true, і guardrail "
          "дозволяє його, тільки коли користувач сам просить змінити (change/replace/update/змінити…). Повторний "
          "ідентичний запис за один запуск блокується. У звіті рис. 5: Ivanenko Oleh – 409, агент продовжив "
          "ланцюжок."),
    ("q", "Чи можна вірити фінальній відповіді моделі?"),
    ("p", "Не повністю: модель може написати, що сесію почато, хоча такого виклику не було. Тому під відповіддю "
          "агент друкує «Changes made (from tool results)» – цей рядок складає код з реальних статусів "
          "інструментів, а не модель."),
    ("q", "Чому мала локальна модель, а не GPT?"),
    ("p", "Немає ключів і медичні дані не йдуть назовні. Код на OpenAI SDK – для GPT достатньо змінити "
          "LLM_BASE_URL, LLM_MODEL, LLM_API_KEY. Мінус – швидкість і якість; я показала у звіті її помилки "
          "(вигадана норма 4 год; пропущене поле type, через що мовчки писалося pain – тепер type і location "
          "обов'язкові)."),
    ("q", "Чим MCP відрізняється від просто REST API?"),
    ("p", "REST треба інтегрувати в кожного агента окремо. MCP – стандартний протокол: будь-який хост сам отримує "
          "список інструментів зі схемами (tools/list) і викликає їх (tools/call). Плюс resources і prompts."),
    ("q", "Які транспорти MCP?"),
    ("p", "stdio – хост запускає сервер процесом і говорить через stdin/stdout; Streamable HTTP – окремий сервер з "
          "одним ендпоінтом /mcp, POST + SSE, сесії. У мене обидва: `python -m agents.mcp_server --stdio` і "
          ":8090/mcp."),
    ("q", "Що таке Agent Card?"),
    ("p", "JSON за /.well-known/agent-card.json: ім'я, опис, URL, транспорт JSON-RPC, версія протоколу, можливості, "
          "автентифікація (bearer) і skills з прикладами. За ним consumer знаходить продюсера і перевіряє навичку."),
    ("q", "A2A vs MCP?"),
    ("p", "MCP – агент ↔ інструменти/дані (сервер пасивний). A2A – агент ↔ агент (рівноправні, з власною LLM, "
          "задачами і станами). Мій продюсер всередині використовує інструменти, а з консьюмером говорить через A2A."),
    ("q", "Покажіть ланцюговий виклик."),
    ("p", "«Find patient Kovalenko Mariia. If she has no wear regimen yet, prescribe 120/15/480. Then start a wear "
          "session for her and report discomfort 6». Модель на першому кроці пропонує весь ланцюжок одразу, тому "
          "агент виконує один виклик за крок (рядок «[guardrail] the model proposed N calls at once»): пошук "
          "(hasRegimen: false) → prescribe_regimen → start_wear_session (SAGA, Active) → report_discomfort. "
          "Якби виконувались усі виклики одразу, умова «якщо режиму немає» нічого б не важила."),
    ("q", "Чому інструменти приймають ПІБ, а не UUID?"),
    ("p", "3B-модель погано переносить UUID між кроками і плутала кирилицю з латиницею («Іванenko»). Розв'язання "
          "імені зроблено кодом: пошук, нормалізація літер, при неоднозначності – помилка зі списком кандидатів."),
    ("sec", "6. Слабкі місця"),
    ("ul", [
        "Повільний CPU-інференс і неточні підсумки 3B-моделі – чесно визнавайте: guardrails і безпечні "
        "інструменти захищають від небажаних дій, а не від неточних відповідей (для цього – рядок «Changes made»).",
        "MCP Inspector не запускався в середовищі генерації – перевірка зроблена власним MCP-клієнтом; Inspector "
        "можна запустити: `npx @modelcontextprotocol/inspector` (HTTP, :8090/mcp, Bearer lab4-mcp-test-token).",
        "A2A реалізовано вручну за специфікацією 0.3, без офіційного SDK.",
    ]),
]

# =========================================================================================== ЛР5
CHEATS[5] = [
    ("title", "Підготовка до захисту ЛР5"),
    ("pni", "**Тема:** Безпека сервісних API: CORS, OAuth 2.0 / OIDC, JWT, scopes (каталог lab5)"),
    ("pni", HOW),
    ("sec", "1. Що сказати на початку"),
    ("p", "«Я захистила API трьома шарами. CORS: вбудованим CORSMiddleware у gateway дозволила лише origin "
          "https://cad.kpi.ua, без allow_credentials – сайт кафедри працює з Bearer-токеном; у браузері запит з "
          "сайту кафедри проходить, зі стороннього блокується, і gateway не перезаписує CORS-заголовки. Вхід: "
          "Keycloak, OAuth 2.0 Authorization Code з PKCE, gateway працює як BFF, тримає токени на сервері і сам "
          "оновлює їх через refresh token; підключено сторонній identity provider через OIDC brokering – кнопка "
          "KPI SSO. Авторизація: кожен запит несе JWT; підпис RS256, термін, issuer і audience перевіряє і gateway, "
          "і кожен сервіс (Zero Trust). Для кожного сервісу є окремі scopes – застосунок пацієнта не може змінити "
          "режим (403 insufficient_scope); критичні scopes додатково прив'язані до ролі clinician, а пацієнт бачить "
          "лише власні дані (об'єктна авторизація, 403 access_denied). Додатково CSRF-захист і rate limiting до й "
          "після автентифікації.»"),
    ("sec", "2. Як влаштована програма"),
    ("table", "Карта файлів lab5", FILES, [
        ["infra/keycloak/gen_realms.py", "генерує реалми: prosthesis (клієнти, scopes, ролі, role scope mapping, "
                                         "користувачі, IdP) і kpi-sso"],
        ["common/security.py", "SCOPE_RULES, SCOPE_ROLES, verify_token (PyJWT + JWKS), authorize() → 401/403, "
                               "ensure_patient_access(), RateLimiter"],
        ["common/svc.py", "middleware у кожному сервісі викликає authorize() і кладе claims у контекст запиту; "
                          "token relay у Discovery.call"],
        ["services/gateway/app.py", "CORSMiddleware, /auth/login, /auth/callback (PKCE), /auth/logout, сесії BFF з "
                                    "refresh, CSRF, rate limit (IP і sub)"],
        ["scripts/auth_demo.py", "перевірка 401/403/429, чужі дані, CORS, CSRF, Zero Trust, client credentials"],
    ], W),
    ("p", "**Вхід (Authorization Code + PKCE):** /auth/login генерує state, nonce і code_verifier, редирект на "
          "Keycloak з code_challenge = SHA256(verifier) → користувач вводить пароль (або через KPI SSO) → Keycloak "
          "повертає code на /auth/callback → gateway міняє code + verifier на токени (back-channel) → перевіряє "
          "підпис ID token за JWKS, aud = клієнт і nonce → серверна сесія (access, refresh і ID token), у браузер – "
          "HttpOnly cookie sid і csrf_token. За 30 с до кінця 5-хвилинного access token gateway оновлює його через "
          "refresh token; /auth/logout завершує і SSO-сесію Keycloak."),
    ("p", "**Виклик API:** Bearer-токен (або сесія BFF → токен) → ліміт за IP → authorize(): підпис за JWKS, exp, "
          "iss, aud = prosthesis-api, потрібний scope за SCOPE_RULES і роль за SCOPE_ROLES → ліміт за sub → проксі з "
          "тим самим токеном → сервіс знову перевіряє токен, а ендпоінт – належність даних (ensure_patient_access)."),
    ("table", "Тестові облікові записи (локальний стенд)", ["Хто", "Логін / пароль", "Клієнт"], [
        ["Лікар", "dr.petrenko / Clinician#2026", "clinician-portal – усі 8 scopes"],
        ["Пацієнт", "ivanenko / Patient#2026x", "patient-app – 6 scopes; через clinician-portal – ті самі 6"],
        ["Зовнішній IdP", "student.kpi / Student#2026", "кнопка «KPI SSO»"],
        ["Агенти", "client_credentials prosthesis-agents / agents-test-secret", "без profile.write"],
    ], [3, 6, 6]),
    ("sec", "3. Що запустити"),
    ("code", """cd lab5 && ./deploy.sh
# браузер: http://localhost:8080/auth/login?client=clinician-portal  -> сторінка з токеном
# браузер: http://localhost:8080/auth/login?client=patient-app       -> обмежені scopes
curl -i localhost:8080/api/patients?name=a                            # 401 + WWW-Authenticate
curl -i -X OPTIONS localhost:8080/api/patients -H 'Origin: https://cad.kpi.ua' \\
     -H 'Access-Control-Request-Method: PUT'                          # 200, ACAO=cad.kpi.ua
python3 scripts/auth_demo.py <токен_лікаря> <токен_пацієнта> <sid> <csrf_token>
# Keycloak admin: http://localhost:8180 (admin / пароль з .env)"""),
    ("p", "**Що коментувати:** токен на jwt.io (header/payload/signature, scope, aud, exp 5 хв); 403 "
          "insufficient_scope для пацієнта на PUT режиму; 403 access_denied на дані іншого пацієнта, а пошук "
          "повертає лише власний запис; прямий виклик сервісу без токена – 401 (Zero Trust); 429 з Retry-After; "
          "CSRF – 403 без заголовка."),
    ("sec", "4. Словник"),
    ("ul", [
        "**AuthN** – хто ти (401), **AuthZ** – що можна (403).",
        "**OAuth 2.0** – делегована авторизація; **OIDC** – шар ідентифікації (ID token, UserInfo, discovery).",
        "**PKCE** – захист обміну code: без code_verifier перехоплений code марний.",
        "**JWT** = header.payload.signature (Base64URL), RS256 – асиметричний підпис, ключі в JWKS.",
        "**Scope** – дозвіл на тип дії; **least privilege** – мінімум прав.",
        "**BOLA / IDOR** – доступ до чужого об'єкта за його id (№ 1 в OWASP API Top 10); захист – об'єктна "
        "авторизація.",
        "**BFF** – бекенд для фронтенду тримає токени, браузер – лише cookie.",
        "**Refresh token** – отримання нового access token без повторного входу.",
        "**CORS** – дозвіл браузеру читати відповіді з іншого origin; **CSRF** – підробка запиту від імені "
        "залогіненого користувача.",
    ]),
    ("sec", "5. Можливі питання викладача"),
    ("q", "Як ви дозволили доступ cad.kpi.ua і де перевірили, що gateway не перезаписує заголовки?"),
    ("p", "CORSMiddleware з allow_origins=['https://cad.kpi.ua'] і allow_credentials=False: сайт працює з "
          "Bearer-токеном, а cookie BFF (SameSite=Lax) у міжсайтові fetch не йде. Проксі формує нову відповідь, а "
          "middleware додає CORS-заголовки після обробника; у тесті є і ACAO/Expose-Headers (без "
          "Allow-Credentials), і X-Served-By від сервісу. У браузері fetch з cad.kpi.ua → 200, з evil.example → "
          "помилка CORS."),
    ("q", "Чому не allow_origins=['*']?"),
    ("p", "'*' відкрило б API будь-якому сайту, а разом з credentials його забороняє специфікація. Дозволяємо лише "
          "потрібний origin і не більше прав, ніж треба (credentials вимкнено)."),
    ("q", "Навіщо PKCE, якщо є state?"),
    ("p", "state захищає від CSRF у flow, PKCE – від перехоплення code (мобільні, SPA): обміняти code може лише "
          "той, хто знає verifier. OAuth 2.1 вимагає PKCE для всіх клієнтів."),
    ("q", "Чому токени не в localStorage?"),
    ("p", "localStorage доступний будь-якому JS – XSS вкраде токен. У BFF токен на сервері, у браузері HttpOnly "
          "cookie. Ціна – потрібен CSRF-захист, тому double-submit X-CSRF-Token."),
    ("q", "Що перевіряється в JWT?"),
    ("p", "Підпис RS256 за публічним ключем із JWKS (за kid), лише алгоритм RS256 (alg=none відхиляється), exp/iat "
          "з допуском 10 с, iss = реалм Keycloak, aud = prosthesis-api, наявність sub. Потім scope під маршрут і "
          "роль. ID token при вході теж перевіряється за JWKS (aud = клієнт, nonce)."),
    ("q", "Що таке Zero Trust у вашій роботі?"),
    ("p", "Внутрішня мережа не вважається довіреною: кожен сервіс сам перевіряє токен. Прямий виклик "
          "wear-tracking-service в обхід gateway без токена – 401. Міжсервісні виклики йдуть з токеном користувача "
          "(token relay)."),
    ("q", "Як реалізовані scopes різних сервісів?"),
    ("p", "Client scopes Keycloak: profile.read/write, wear.read/write, discomfort.read/write, reminders.read, "
          "reports.read. Клієнту дозволено лише певний набір (patient-app без profile.write і reports.read). "
          "SCOPE_RULES мапить метод+шлях на scope, невідомий маршрут – 403 (deny by default). Обмеження лише за "
          "клієнтом мало: clinician-portal публічний, і пацієнт може увійти через нього. Тому profile.write і "
          "reports.read мають role scope mapping на роль clinician (Keycloak не видасть їх без ролі), а SCOPE_ROLES "
          "у коді ще раз перевіряє роль (defense in depth)."),
    ("q", "Чи може пацієнт побачити дані іншого пацієнта?"),
    ("p", "Ні. Scope каже, яку дію можна, але не з якими даними. Id запису пацієнта дорівнює id його облікового "
          "запису в Keycloak (sub; лікар реєструє пацієнта з accountId). Кожен ендпоінт з даними пацієнта викликає "
          "ensure_patient_access: clinician – будь-який пацієнт, patient – лише patientId = sub, інакше 403 "
          "access_denied. Для сесій і нагадувань власника спершу читають з БД, а пошук для пацієнта повертає лише "
          "власний запис."),
    ("q", "Як підключено сторонній IdP?"),
    ("p", "Identity brokering по OIDC: у реалмі prosthesis IdP kpi-sso (окремий реалм Keycloak грає роль "
          "зовнішнього провайдера). Користувач створюється при першому вході, mapper дає роль patient, claim "
          "identity_provider=kpi-sso. GitHub/Atlassian – той самий механізм, змінюються лише URL і client id/secret."),
    ("q", "Чим автентифікація відрізняється від авторизації?"),
    ("p", "AuthN – перевірка особи (Keycloak, пароль, IdP) → 401 при невдачі. AuthZ – перевірка прав (scope, роль, "
          "належність даних) → 403."),
    ("q", "Які OAuth grant flows знаєте?"),
    ("p", "Authorization Code (+PKCE) – користувачі; Client Credentials – сервіси (агенти, генератор "
          "навантаження); Device Code – пристрої без браузера; Refresh Token – у нас ним gateway оновлює токен "
          "сесії BFF. Implicit і Password – застарілі, вимкнені."),
    ("q", "Що буде, коли токен прострочиться?"),
    ("p", "Access token живе 5 хв. Для cookie-сесії BFF gateway сам оновлює його через refresh token за 30 с до "
          "кінця (у журналі «AUTH: access token refreshed»; перевірено запитом через 4 хв 50 с після входу); якщо "
          "Keycloak відмовив – сесія видаляється, 401. Клієнт з Bearer отримує 401 invalid_token і оновлює токен "
          "сам. JWT не відкликаються, тому короткий термін життя."),
    ("q", "Як працює rate limiting?"),
    ("p", "Два рівні: до автентифікації – 100 запитів / 10 с на IP (потік неправильних токенів, /auth/login), після "
          "неї – ковзне вікно 30 запитів / 10 с на sub токена. Відповідь 429 з Retry-After; у тесті з 40 запитів "
          "поспіль 17 отримали 429."),
    ("sec", "6. Слабкі місця"),
    ("ul", [
        "HTTP без TLS – лише localhost; у продакшені TLS на gateway, sslRequired і HSTS.",
        "Сесії BFF і незавершені входи (до 5 хв) у пам'яті gateway – при кількох інстансах gateway потрібен Redis.",
        "DEV_SHOW_TOKEN показує токен на сторінці – лише для навчального стенда.",
        "Для CORS-тесту в браузері вимикався Local Network Access Chrome (захист запитів з публічних сайтів на "
        "localhost) – до CORS він не стосується.",
    ]),
]

# =========================================================================================== ЛР6
CHEATS[6] = [
    ("title", "Підготовка до захисту ЛР6"),
    ("pni", "**Тема:** Спостережуваність і AIOps: метрики, логи, трасування, алерти, n8n (каталог lab6)"),
    ("pni", HOW),
    ("sec", "1. Що сказати на початку"),
    ("p", "«Я додала до системи повний стек спостережуваності. Coordinator – це gateway, shards – інстанси сервісів "
          "(wear-tracking ×3, profile ×2). Prometheus сам знаходить усі інстанси через Consul і збирає latency "
          "p50/p95/p99, throughput, error rate, outbox lag і бізнес-метрики. Логи – JSON з trace_id, збираються в "
          "Loki. Трасування OpenTelemetry → Jaeger проходить навіть через outbox і RabbitMQ – одна траса має 63 спани "
          "в 6 сервісах. Дашборд Grafana показує здоров'я кластера, latency, розподіл між шардами і replication lag. "
          "Алерти: InstanceDown і InstanceMissing (вузол завис або зник), HighLatencyP99, HighErrorRate, "
          "ReplicationLag, ConsumerLag. Alertmanager шле їх у n8n: workflow створює тікет, LLM робить тріаж, при "
          "спайку latency автоматично знімає деградацію з інстансу (на стенді це імітація відкату) і закриває тікет "
          "після розв'язання алерту. Шар безпеки взято з ЛР5.»"),
    ("sec", "2. Як влаштована програма"),
    ("table", "Карта файлів lab6", FILES, [
        ["common/observability.py", "JSON-логер з trace_id, OpenTelemetry, метрики Prometheus, CHAOS"],
        ["common/svc.py", "middleware: метрики на кожен запит, /metrics, /chaos; trace context в outbox і AMQP"],
        ["infra/prometheus/*.yml", "consul_sd_configs, relabel (job, container, role), правила алертів (зокрема "
                                   "InstanceMissing)"],
        ["infra/alertmanager/alertmanager.yml", "маршрут у webhook n8n, send_resolved"],
        ["infra/grafana/gen_dashboard.py", "дашборд як код; datasources Prometheus, Loki, Jaeger"],
        ["infra/promtail/promtail.yml", "збір логів контейнерів через Docker API → Loki"],
        ["infra/n8n/gen_workflow.py", "workflow «AIOps: incident response»"],
        ["services/incident-tracker/app.py", "тікети INC-N (аналог Jira), :8099 лише на 127.0.0.1, Bearer-токен"],
        ["scripts/load.py, chaos.py", "навантаження 10 req/s; деградація конкретного інстансу"],
        ["scripts/incident_drill.py", "сценарії інцидентів: latency, node down (pause і stop), replication lag"],
    ], W),
    ("p", "**Ланцюг алерту:** chaos +900 мс на wear-tracking-2 → гістограма latency цього інстансу → PromQL "
          "histogram_quantile(0.99) > 0,5 с протягом 20 с → Alertmanager → POST у n8n /webhook/alertmanager → "
          "Normalize → Firing? → Known alert? → Create ticket (Bearer-токен) → паралельно: HighLatencyP99? → POST "
          "/chaos {delay_ms: 0} на адресу з мітки instance (скидання ін'єкції) → Update ticket; First of burst? → "
          "AI triage (Ollama) → Update ticket → p99 падає → resolved → Close ticket. На прогоні: алерт за 30 с, "
          "тікет і відкат ще за 3 с, тріаж ще за 9 с."),
    ("sec", "3. Що запустити"),
    ("code", """cd lab6 && WEAR=3 PROFILE=2 ./deploy.sh        # 23 контейнери, ~2 хв
python3 scripts/load.py --seconds 300 --rps 10 &  # навантаження
# Grafana    http://localhost:3000  -> Dashboards -> SOA -> Prosthesis
# Prometheus http://localhost:9090/targets і /alerts ; Jaeger http://localhost:16686
python3 scripts/chaos.py wear-tracking-service 2 --delay 900   # спайк latency
# ~1 хв: алерт -> n8n -> тікет http://localhost:8099 -> авто-дія -> закриття
# або все разом: python3 scripts/incident_drill.py (~5 хв, хронологія як на рис. 8)
docker pause prosthesis-wear-tracking-service-3   # вузол завис: InstanceDown; потім docker unpause
docker stop prosthesis-wear-tracking-service-3    # вузол зник: InstanceMissing; потім docker start
docker compose stop rabbitmq                      # replication lag; потім start rabbitmq
# n8n http://localhost:5678 (admin@lab6.test / N8N_OWNER_PASSWORD з .env) -> Executions"""),
    ("p", "**Порада:** перед захистом запустіть стенд і навантаження хоча б на 2 хв, щоб графіки були заповнені, і "
          "прогрійте модель: docker compose exec -T ollama ollama run qwen2.5-3b-t2 \"Reply OK\" < /dev/null "
          "(перший виклик вантажить модель кілька хвилин, далі тріаж ~10 с). Ноутбук – на зарядці, з відкритою "
          "кришкою, Chrome закритий; якщо Mac довго не перезавантажувався і swap заповнений – перезавантажте. У "
          "нормі під 10 запитами/с p99 ≈ 30 мс; на перевантаженому ноутбуці – секунди, і алерти спрацьовують самі."),
    ("sec", "4. Словник"),
    ("ul", [
        "**Три стовпи observability:** метрики (скільки/як швидко), логи (що сталося), траси (де саме в "
        "ланцюжку).",
        "**p50/p95/p99** – перцентилі: 99 % запитів швидші за p99. Рахуються з гістограми histogram_quantile.",
        "**Throughput** – req/s (rate лічильника); **error rate** – частка 5xx.",
        "**Trace / span / trace_id** – траса = дерево спанів; trace_id передається заголовком traceparent (W3C).",
        "**Replication lag** у нас – вік найстаршої невідправленої події в outbox + глибина черг.",
        "**AIOps** – автоматичне виявлення, діагностика і реакція на інциденти.",
    ]),
    ("sec", "5. Можливі питання викладача"),
    ("q", "Що таке coordinator і shards у вашій системі?"),
    ("p", "Завдання написане для розподіленої БД; я відобразила: coordinator – edge-gateway (приймає і розподіляє "
          "запити), shards – інстанси доменних сервісів. Prometheus додає мітку role=coordinator/shard."),
    ("q", "Як Prometheus знаходить нові інстанси?"),
    ("p", "consul_sd_configs: усі сервіси з тегом prosthesis у Consul. Після --scale новий інстанс реєструється в "
          "Consul і автоматично потрапляє в scrape, без змін конфігурації."),
    ("q", "Як рахується p99?"),
    ("p", "Кожен сервіс пише Histogram http_server_request_duration_seconds з бакетами 5 мс…5 с. PromQL: "
          "histogram_quantile(0.99, sum by (le, job) (rate(..._bucket[1m]))) – інтерполяція по бакетах."),
    ("q", "Чому мітка route – шаблон, а не URL?"),
    ("p", "URL містять id пацієнтів – кожен створив би новий часовий ряд (cardinality explosion). Шаблон "
          "/patients/{id} – один ряд."),
    ("q", "Як trace_id потрапляє в логи і через RabbitMQ?"),
    ("p", "OpenTelemetry створює span на вхідний запит; JSON-логер бере trace_id поточного спану. В outbox "
          "зберігається traceparent, relay відновлює контекст, створює span publish і кладе traceparent у заголовки "
          "AMQP; споживач створює span consume як дочірній. Тому траса неперервна."),
    ("q", "Як знайти всі логи одного запиту?"),
    ("p", "У Loki: {compose_service=~\".+\"} |= \"<trace_id>\" – у звіті рис. 4. У Grafana trace_id в лозі – "
          "посилання в Jaeger."),
    ("q", "Як налаштовані алерти?"),
    ("p", "InstanceDown: up==0 10 с (critical); InstanceMissing: інстансів сервісу менше, ніж було за останні "
          "10 хв, 15 с (critical); HighLatencyP99: p99 > 500 мс 20 с; HighErrorRate: 5xx > 5 % 30 с; "
          "ReplicationLag: outbox_oldest_pending_seconds > 10 с; ConsumerLag: черга > 50. Alertmanager групує і шле "
          "в n8n разом із resolved."),
    ("q", "Навіщо два алерти на node down?"),
    ("p", "InstanceDown бачить інстанс, який є в Consul, але не відповідає (завис, pause). Якщо контейнер зупинено "
          "або він довго не проходить health-check, Consul знімає реєстрацію, ціль зникає з Prometheus, ряд up стає "
          "stale – і InstanceDown розв'язується, хоча вузла немає. Це видно на стенді: pause понад 2 хв → "
          "дереєстрація → InstanceDown resolved, а через ~20 с спрацював InstanceMissing. Він порівнює поточну "
          "кількість інстансів з максимумом за 10 хв; зникнення всіх інстансів враховано через `or ... * 0`."),
    ("q", "Що робить n8n і що в ньому «агентного»?"),
    ("p", "Workflow сам приймає алерт, створює тікет, просить LLM пояснити причину і перший крок діагностики і для "
          "latency виконує автоматичну дію над конкретним інстансом – POST /chaos з нульовою затримкою, після чого "
          "фіксує дію в тікеті і закриває його при resolved. На стенді деградація штучна, тож це лише скасування "
          "ін'єкції, тобто імітація відкату; у реальній системі тут був би rollback релізу через CD або перезапуск "
          "інстансу через оркестратор."),
    ("q", "Чому спрацювали алерти latency і на gateway та discomfort-service?"),
    ("p", "Каскад: вони синхронно викликають повільний інстанс, тож їхня p99 теж зросла. Тому є кореляція: "
          "incident-tracker зберігає назву алерту, і новий тікет з тією самою назвою, поки відкритий перший тікет "
          "серії (вікно 10 хв), отримує correlated_with = INC-перший; n8n (IF «First of burst?») не шле його в LLM. "
          "На прогоні: 3 тікети p99 → 1 запит до LLM, 5 тікетів ReplicationLag → 1 запит."),
    ("q", "Навіщо кореляція, якщо LLM і так відповідає?"),
    ("p", "LLM працює на CPU і обробляє запити по одному (~10 с–1 хв). Без кореляції один інцидент давав 9 запитів, "
          "черга не встигала за таймаут 10 хв, а сама LLM забирала 4–6 ядер і гальмувала сервіси → нові алерти → ще "
          "більше запитів. Тепер – один запит на інцидент, а контейнер Ollama обмежено 2 CPU (cpus: 2.0)."),
    ("q", "Що відбувається з запитами, коли вузол завис?"),
    ("p", "Gateway чекає таймаут. GET (ідемпотентний) повторюється на іншому інстансі – на прогоні 7 разів; POST, "
          "уже надісланий на завислий інстанс, не повторюється (міг виконатися) і отримує 504 – таких було 4 з "
          "~6 500 запитів. Після того як Consul позначає інстанс недоступним, балансувальник його не обирає."),
    ("q", "Яку проблему виявили?"),
    ("p", "Гонку в incident-tracker: номер INC-n рахувався max(id)+1, паралельні виконання n8n отримували конфлікт "
          "(500) – виправлено послідовністю і ON CONFLICT. Node down через docker stop не давав алерту – додала "
          "InstanceMissing. Під тривалим навантаженням: черга LLM-тріажу перевантажувала CPU (→ кореляція і "
          "ліміт 2 CPU для Ollama), а Jaeger all-in-one без ліміту пам'яті зупинив OOM killer (→ "
          "MEMORY_MAX_TRACES=20000). Підсумковий прогін: 10 тікетів, усі закриті автоматично."),
    ("q", "Що таке Slack/Jira у вашій роботі?"),
    ("p", "Тікети створюються у власному incident-tracker (аналог Jira, бо зовнішні акаунти потрібні). Його API "
          "приймає лише запити з Authorization: Bearer $INCIDENT_API_TOKEN (n8n бере його зі змінних оточення), "
          "порт опубліковано тільки на 127.0.0.1. Вузол Slack уже є: достатньо задати SLACK_WEBHOOK_URL у .env."),
    ("q", "Чи є тут безпека з ЛР5?"),
    ("p", "Так, шар безпеки перенесено з ЛР5: перевірка JWT, ролі, об'єктна авторизація, оновлення токена в BFF, "
          "rate limiting; auth_demo.py дає ті самі результати. Ліміти gateway підняті під генератор навантаження "
          "(10 запитів/с): 400 запитів / 10 с на клієнта і 1000 на IP, бо генератор, n8n і браузер працюють з "
          "одного хоста."),
    ("sec", "6. Слабкі місця"),
    ("ul", [
        "Стенд важкий (23 контейнери, ~3 ГБ RAM без LLM); n8n зафіксовано на 1.64, сам n8n радить оновитися.",
        "Ендпоінт /chaos – навчальний, захищений токеном і недоступний через gateway.",
        "Немає довготривалого зберігання метрик і sampling трас – для продакшену Thanos/Mimir, tail sampling.",
        "Авто-дія виконується для кожного алерту latency, навіть похідного (для здорових інстансів це no-op).",
        "Кореляція проста – за назвою алерту в 10-хвилинному вікні, а не за топологією викликів: першим у серії "
        "може бути симптом (gateway), а не причина.",
        "InstanceMissing спрацьовує і на плановий scale-down протягом 10-хвилинного вікна – свідомий компроміс.",
    ]),
]
