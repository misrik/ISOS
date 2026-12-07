# -*- coding: utf-8 -*-
import json
from pathlib import Path

IMG = "real6/png/"
SH = "real6/shots/"
DG = "old6/"
O = Path(__file__).parent / "real6"

METRICS_CODE = """HTTP_LATENCY = Histogram("http_server_request_duration_seconds", "HTTP request processing time",
                         ["method", "route", "status"],
                         buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0))
HTTP_REQUESTS = Counter("http_server_requests", "Number of HTTP requests", ["method", "route", "status"])
OUTBOX_OLDEST = Gauge("outbox_oldest_pending_seconds", "Age of the oldest unsent event")
OUTBOX_LAG    = Histogram("outbox_publish_lag_seconds", "Outbox write -> broker confirm")
EVENTS_CONSUMED = Counter("events_consumed", "Consumed messages", ["queue", "type", "result"])
BUSINESS = Counter("business_events", "Domain business events", ["event"])  # saga_completed, discomfort_severe …

@app.middleware("http")                               # у кожному сервісі (common/svc.py)
async def served_by(request, call_next):
    t0 = time.perf_counter()
    response = await call_next(request)
    route = request.scope["route"].path               # шаблон маршруту, а не конкретний URL
    HTTP_LATENCY.labels(request.method, route, response.status_code).observe(time.perf_counter() - t0)
    HTTP_REQUESTS.labels(request.method, route, response.status_code).inc()"""

PROM_CFG = """scrape_configs:
  - job_name: services                       # coordinator + shards: усі інстанси з Consul
    consul_sd_configs: [{ server: consul:8500, tags: [prosthesis] }]
    relabel_configs:
      - { source_labels: [__meta_consul_service], target_label: job }
      - { source_labels: [__meta_consul_service_metadata_instance], target_label: container }
      - { target_label: role, replacement: shard }
      - { source_labels: [__meta_consul_service], regex: edge-gateway, target_label: role,
          replacement: coordinator }
  - job_name: rabbitmq                       # глибина черг (відставання споживачів)
    metrics_path: /metrics/detailed
    params: { family: [queue_coarse_metrics, queue_consumer_count] }
    static_configs: [{ targets: ["rabbitmq:15692"] }]"""

LOG_CODE = """class JsonFormatter(logging.Formatter):
    def format(self, record):
        ctx = trace.get_current_span().get_span_context()      # OpenTelemetry
        doc = {"ts": ..., "level": record.levelname, "service": SERVICE, "instance": INSTANCE,
               "logger": record.name, "msg": record.getMessage()}
        if ctx.is_valid:
            doc["trace_id"] = format(ctx.trace_id, "032x")       # кореляційний ID (W3C Trace Context)
            doc["span_id"] = format(ctx.span_id, "016x")
        return json.dumps(doc, ensure_ascii=False)

# трасування: FastAPI, httpx, asyncpg – автоінструментація; RabbitMQ – вручну
FastAPIInstrumentor.instrument_app(app); HTTPXClientInstrumentor().instrument(); AsyncPGInstrumentor().instrument()

async def outbox_add(conn, routing_key, data):
    event = make_event(routing_key, data)
    event["_trace"] = inject_context()                 # traceparent переживає асинхронну межу outbox
    ...
# relay:    with tracer.start_as_current_span(f"publish {key}", kind=PRODUCER, context=extract(event["_trace"])):
#               exchange.publish(Message(..., headers=inject_context()))       # traceparent у заголовках AMQP
# consumer: with tracer.start_as_current_span(f"consume {type}", kind=CONSUMER, context=extract(headers)): ..."""

ALERTS = """- alert: InstanceDown                 # node down: ціль є в Consul, але не відповідає
  expr: up{job!~"prometheus|rabbitmq"} == 0
  for: 10s
  labels: { severity: critical }
- alert: InstanceMissing              # node down: інстанс зник з реєстру (зупинений / дереєстрований)
  expr: max_over_time(count by (job) (up{job!~"prometheus|rabbitmq"})[10m:15s])
          - (count by (job) (up{job!~"prometheus|rabbitmq"})
             or max_over_time(count by (job) (up{job!~"prometheus|rabbitmq"})[10m:15s]) * 0) > 0
  for: 15s
  labels: { severity: critical }
- alert: HighLatencyP99                # p99 > 500 мс на інстансі
  expr: histogram_quantile(0.99, sum by (le, job, instance, container)
          (rate(http_server_request_duration_seconds_bucket{route!="unmatched"}[30s]))) > 0.5
  for: 20s
- alert: HighErrorRate                 # частка 5xx > 5 %
  expr: sum by (job) (rate(http_server_requests_total{status=~"5.."}[1m]))
          / sum by (job) (rate(http_server_requests_total[1m])) > 0.05
- alert: ReplicationLag                # outbox не доставляє події > 10 с
  expr: max by (job, container) (outbox_oldest_pending_seconds) > 10
  for: 10s
- alert: ConsumerLag                   # черга RabbitMQ > 50 необроблених повідомлень
  expr: sum by (queue) (rabbitmq_detailed_queue_messages_ready) > 50

# Alertmanager -> n8n
receivers: [{ name: n8n-incident, webhook_configs: [{ url: http://n8n:5678/webhook/alertmanager,
                                                     send_resolved: true }] }]"""


def tbl_latency():
    d = json.loads((O / "promql.json").read_text())
    jobs = sorted({j for j, _, _ in d["lat"]}, key=lambda j: (j != "edge-gateway", j))
    v = {(j, q): x for j, q, x in d["lat"]}
    rows = []
    for j in jobs:
        if j == "incident-tracker":
            continue
        f = lambda x: "—" if x is None or x != x else f"{x * 1000:.1f}"
        rows.append([j + (" (coordinator)" if j == "edge-gateway" else ""), f(v.get((j, "p50"))), f(v.get((j, "p95"))),
                     f(v.get((j, "p99"))), f"{d['thr'].get(j, 0):.2f}", f"{100 * d['err'].get(j, 0):.1f} %"])
    return rows


C = []
a = C.append
a(("title",))
a(("pni", "**Тема:** Метрики, логи, трасування як основа аналітики та автопідтримки"))
a(("pni", "**Ключові аспекти:** observability stack (Prometheus + Grafana, Loki, Jaeger, OpenTelemetry); "
          "структуровані логи з кореляційними ID; технічні та бізнес-метрики; розподілене трасування; AIOps – "
          "виявлення аномалій, автоматична реакція, відкат за спайком latency."))
a(("pni", "**Свій варіант:** Хмарна інформаційна система обліку часу носіння протеза упродовж дня з "
          "нагадуванням про перерви та фіксацією дискомфорту (шкала 1-10)."))
a(("hc", "Хід роботи"))
a(("ol", [
    "Monitoring setup: (a) збір метрик latency (p50, p95, p99), throughput, error rate для coordinator і shards; "
    "(b) структуровані логи з trace ID для відстеження запитів через систему; (c) дашборд з ключовими "
    "метриками: здоров'я кластера, replication lag, розподіл між шардами; (d) алерти на критичні події: node "
    "down, висока latency (p99 > порогу), replication lag > N секунд.",
    "n8n agentic automated incident response: workflow, що слухає систему алертів і автоматично створює "
    "інцидент-тікети (Slack/Jira тощо).",
]))
a(("break",))

a(("hc", "Виконання роботи"))
a(("p", "Роботу виконано на системі з попередніх лабораторних (каталог `lab6/` – копія ЛР5 з безпекою, SAGA та "
        "outbox). Термінологію завдання відображено на нашу архітектуру так: **coordinator** – edge-gateway "
        "(єдина точка входу, що розподіляє запити), **shards** – інстанси доменних сервісів (wear-tracking-service "
        "масштабовано до 3 інстансів, patient-profile-service – до 2), **replication lag** – затримка поширення "
        "змін між сервісами: вік найстаршої невідправленої події в outbox, затримка публікації і глибина черг "
        "RabbitMQ. До `docker-compose.yml` додано Prometheus, Alertmanager, Grafana, Loki + Promtail, Jaeger "
        "(OTLP), n8n, Ollama (LLM з ЛР4 для AI-тріажу) та сервіс тікетів `incident-tracker`. Обидва важкі "
        "компоненти обмежено: контейнер Ollama – 2 CPU (`cpus: 2.0`, модель з `num_thread 2`), щоб LLM, яка "
        "обробляє запити на CPU, не забирала процесор у сервісів, інциденти яких вона діагностує; Jaeger "
        "зберігає в пам'яті не більше 20 000 трас (`MEMORY_MAX_TRACES`), бо без ліміту після кількох годин "
        "навантаження його зупинив OOM killer. Схему наведено на "
        "рис. 1; уся система (23 контейнери) розгортається командою `WEAR=3 PROFILE=2 ./deploy.sh`. Шар безпеки "
        "перенесено з виправленої ЛР5: перевірка JWT, ролі клієнтів у Keycloak, перевірка доступу до об'єктів "
        "(пацієнт бачить лише власні дані), оновлення токена в BFF і rate limiting. Сценарій `scripts/auth_demo.py` "
        "на стенді ЛР6 дає ті самі результати, що й у ЛР5: чужі дані пацієнта – 403, пошук повертає лише власний "
        "запис, CSRF без токена – 403. Ліміти gateway підняті під генератор навантаження (10 запитів/с): 400 "
        "запитів за 10 с на клієнта і 1000 на IP (генератор, навчання та браузери працюють з одного хоста)."))
a(("img", DG + "fig01.png", "Архітектура спостережуваності та автоматичної реакції на інциденти", 17))

a(("task", "1a. Збір метрик: latency (p50, p95, p99), throughput, error rate"))
a(("p", "Кожен сервіс через спільну бібліотеку (`common/observability.py`) публікує метрики у форматі Prometheus на "
        "`/metrics`. Тривалість запиту – гістограма з мітками методу, **шаблону маршруту** (щоб id у URL не "
        "створювали нескінченну кількість часових рядів) і статусу; з неї Prometheus обчислює перцентилі "
        "`histogram_quantile(0.99, …)`. Throughput – `rate()` лічильника запитів, error rate – частка відповідей 5xx. "
        "Додатково – затримка синхронних викликів інших сервісів, метрики outbox (кількість і вік невідправлених "
        "подій, гістограма затримки публікації), спожиті повідомлення за результатом (ok, duplicate, "
        "dead-lettered) і бізнес-метрики (завершені/компенсовані саги, дискомфорт за тяжкістю)."))
a(("code", METRICS_CODE))
a(("p", "Prometheus знаходить цілі через **Consul service discovery** (реєстр з ЛР2): нові інстанси після "
        "масштабування автоматично потрапляють у збір метрик без зміни конфігурації. Relabeling додає мітки "
        "`job` (сервіс), `container` (інстанс) і `role` (coordinator/shard). Метрики черг збирає вбудований "
        "плагін `rabbitmq_prometheus`. Інтервал збору – 5 с."))
a(("code", PROM_CFG))
a(("p", "Генератор навантаження (`scripts/load.py`) отримує токен через OAuth Client Credentials (клієнт "
        "`load-generator`, ЛР5) і з частотою 10 запитів/с виконує змішаний сценарій: читання профілів, "
        "денних журналів і звітів, старт/завершення сесій (SAGA), фіксацію дискомфорту. Значення метрик під "
        "навантаженням наведено в табл. 1 і на рис. 2 (фрагмент `/metrics`)."))
a(("table", "Latency, throughput і error rate за даними Prometheus (вікно 1 хв, під навантаженням)",
   ["Сервіс", "p50, мс", "p95, мс", "p99, мс", "req/s", "5xx"], tbl_latency(), [5.6, 2.0, 2.0, 2.0, 2.0, 2.0]))
a(("img", IMG + "t6_metrics.png", "Метрики сервісу у форматі Prometheus (фрагмент /metrics gateway)", 17))

a(("task", "1b. Структуровані логи з trace ID"))
a(("p", "Усі сервіси пишуть логи в stdout у форматі JSON (одна подія – один рядок) з полями `ts`, `level`, "
        "`service`, `instance`, `logger`, `msg` і кореляційними ідентифікаторами `trace_id`/`span_id` за стандартом "
        "**OpenTelemetry / W3C Trace Context**. Трасування реалізовано OpenTelemetry SDK з експортом OTLP/HTTP у "
        "Jaeger: автоінструментація FastAPI (вхідні запити), httpx (синхронні виклики сервісів, заголовок "
        "`traceparent`) і asyncpg (SQL-запити). Найскладніша частина – асинхронна межа: контекст траси "
        "зберігається в конверті події в outbox, relay відновлює його і створює span `publish` (PRODUCER), "
        "передає `traceparent` у заголовках AMQP, а споживач створює span `consume` (CONSUMER) як нащадок. "
        "Тому один запит користувача дає одну трасу через gateway, кілька сервісів, БД, outbox і брокер – "
        "аж до відповіді учасника саги. Відповіді містять заголовок `X-Trace-Id`."))
a(("code", LOG_CODE))
a(("p", "Promtail збирає логи контейнерів через Docker API і надсилає в Loki, виділяючи мітки `service` і "
        "`level`. У Grafana для Loki налаштовано derived field: `trace_id` у лозі стає посиланням на трасу в "
        "Jaeger. На рис. 3 – JSON-логи, на рис. 4 – усі логи різних сервісів, знайдені в Loki за одним "
        "`trace_id`, на рис. 5 – ця сама траса в Jaeger."))
a(("img", IMG + "t6_logs.png", "Структуровані JSON-логи з trace_id і span_id", 17))
a(("img", IMG + "t6_loki.png", "Пошук у Loki за trace_id: логи запиту з різних сервісів", 17))
a(("img", SH + "jaeger_trace.png", "Розподілена траса POST /api/discomfort у Jaeger: 6 сервісів, 63 спани (HTTP, SQL, outbox, RabbitMQ)", 17))

a(("task", "1c. Дашборд ключових метрик"))
a(("p", "Дашборд Grafana «Prosthesis – SOA observability» провіжиниться з коду (`infra/grafana/gen_dashboard.py`; "
        "джерела даних Prometheus, Loki і Jaeger – з `provisioning`). Розділи: **Cluster health** – кількість "
        "здорових і недоступних інстансів, активні алерти, стан `up` кожного інстансу в часі; **Latency і "
        "throughput** – p50/p95/p99 coordinator, p99 шардів за сервісами та інстансами, req/s, error rate; "
        "**Shard distribution** – розподіл запитів між інстансами wear-tracking і patient-profile; **Replication "
        "lag** – вік найстаршої події в outbox, p95 затримки публікації, глибина черг RabbitMQ; **Business** – "
        "доменні події за хвилину і журнал помилок з Loki. Дашборд у нормальному режимі – на рис. 6."))
a(("img", SH + "grafana_ok.png", "Дашборд Grafana під навантаженням (нормальний режим)", 17))

a(("task", "1d. Алерти на критичні події"))
a(("p", "Правила алертів Prometheus (`infra/prometheus/alerts.yml`) перевіряються кожні 5 с; Alertmanager групує "
        "алерти за назвою, сервісом та інстансом і надсилає їх (разом із повідомленнями про розв'язання) у "
        "webhook n8n:"))
a(("code", ALERTS))
a(("p", "Для node down потрібні два правила. `InstanceDown` спрацьовує, коли інстанс ще є в Consul, але не "
        "відповідає (завис, призупинений). Якщо ж контейнер зупинено, сервіс сам знімає реєстрацію (або Consul "
        "видаляє його після невдалих health-check), ціль зникає з Prometheus, ряд `up` стає stale і "
        "`InstanceDown` розв'язався б, хоча вузла немає. Тому `InstanceMissing` порівнює поточну кількість "
        "інстансів сервісу з максимумом за останні 10 хв; зникнення всіх інстансів сервісу (`count` порожній) "
        "теж враховується через `or ... * 0`. Плановий scale-down так само дає цей алерт протягом 10-хвилинного "
        "вікна – це свідомий компроміс для навчального стенда."))

a(("task", "2. n8n: агентна автоматична реакція на інциденти"))
a(("p", "Workflow «AIOps: incident response» зберігається як код (`infra/n8n/gen_workflow.py` → JSON) і "
        "автоматично імпортується та активується під час запуску контейнера n8n (`n8n import:workflow`, "
        "`update:workflow --active=true`). Кроки workflow (рис. 7):"))
a(("ol", [
    "**Alertmanager webhook** – приймає POST від Alertmanager і одразу відповідає 200;",
    "**Normalize alerts** (Code) – розбиває групу на окремі алерти: fingerprint, статус, назва, severity, сервіс, "
    "контейнер, адреса інстансу, summary/description, startsAt;",
    "**Firing?** (IF) – нові алерти йдуть на тріаж, розв'язані – на закриття тікета;",
    "**Known alert? → New alert?** – запит до `incident-tracker` (`GET /tickets/known`): Alertmanager повторно надсилає "
    "активні алерти, тож тікет і тріаж створюються лише для алерту, якого ще немає в системі (інакше LLM отримувала б "
    "той самий запит щоразу);",
    "**Create ticket** – POST у `incident-tracker` (аналог Jira; його API приймає лише запити з сервісним "
    "токеном `Authorization: Bearer $INCIDENT_API_TOKEN`, який n8n бере зі змінних оточення, а порт "
    "опубліковано тільки на `127.0.0.1`): тікет INC-N з severity, сервісом, інстансом і "
    "описом створюється одразу, тож повторні сповіщення про цей алерт уже бачать його; ідемпотентність – за "
    "fingerprint і startsAt алерту;",
    "**First of burst? → AI triage → Update ticket** – паралельно з рештою кроків запит до LLM (Qwen2.5-3B в "
    "Ollama): 2 речення про ймовірну причину і перший крок діагностики; результат дописується в тікет. Збій LLM "
    "не блокує процес (`onError: continueRegularOutput`). Одна несправність часто піднімає той самий алерт на "
    "кількох сервісах (повільний шард підвищує p99 усіх, хто його викликає), тому `incident-tracker` корелює "
    "тікети: новий тікет з тією самою назвою алерту, поки відкритий перший тікет серії (вікно 10 хв), "
    "отримує посилання `correlated_with` на нього і не надсилається в LLM. Так LLM, що працює на CPU і обробляє "
    "запити по одному, отримує один запит на інцидент, а не на кожен симптом;",
    "**HighLatencyP99? → Auto-rollback (chaos reset)** – для спайку latency виконується автоматична дія над "
    "конкретним інстансом: `POST /chaos` з нульовою затримкою за адресою з мітки `instance`, після чого тікет "
    "доповнюється записом про виконану дію. На стенді деградація штучна, тож ця дія лише скасовує ін'єкцію "
    "і імітує відкат; у реальній системі на цьому місці був би виклик CD-системи (rollback релізу) або "
    "перезапуск інстансу через оркестратор;",
    "**Slack configured? → Notify Slack** – якщо задано `SLACK_WEBHOOK_URL`, публікується повідомлення в канал;",
    "**Close ticket** – при `status=resolved` тікет закривається з часом розв'язання.",
]))
a(("img", SH + "n8n_workflow.png", "Workflow n8n «AIOps: incident response»", 17))
a(("p", "Для перевірки використано ін'єкцію деградації: кожен сервіс має захищений токеном ендпоінт `/chaos` "
        "(доступний лише у внутрішній мережі), що додає затримку чи помилки конкретному інстансу "
        "(`scripts/chaos.py`). Сценарії виконано під постійним навантаженням 10 запитів/с, хронологію наведено "
        "на рис. 8:"))
a(("ul", [
    "**Підготовка:** перед сценаріями модель LLM завантажується в пам'ять (warm-up), щоб перший тріаж не чекав "
    "на завантаження моделі;",
    "**Спайк latency:** інстансу wear-tracking-service-2 додано затримку 900 мс → за 30 с p99 цього шарда "
    "перевищив 500 мс → `HighLatencyP99` → n8n за 3 с створив тікет INC-1 і автоматично відкотив деградацію, "
    "ще за 9 с LLM повернула тріаж → latency повернулася до норми, алерт розв'язано, тікет закрито "
    "автоматично. Оскільки цей інстанс синхронно викликають інші сервіси, затримка підняла p99 і в "
    "edge-gateway та discomfort-service, тож n8n створив тікети й для них (для них авто-відкат – безпечна дія "
    "без ефекту). Ці тікети скорельовано: LLM отримала один запит, решта тікетів посилаються на перший тікет "
    "серії (рис. 9–10);",
    "**Node down (зависання):** контейнер wear-tracking-service-3 призупинено (`docker pause`) → `up == 0` → "
    "`InstanceDown` [critical] → тікет з AI-тріажем. GET-запити до цього інстансу після таймауту автоматично "
    "повторено на іншому (7 разів), а 4 POST, які вже було надіслано на призупинений інстанс, отримали 504: "
    "безпечні повтори з ЛР2 не повторюють неідемпотентний запит, який міг бути виконаний. З ~6 500 запитів "
    "прогону це єдині помилки (рис. 11); після відновлення тікет закрито;",
    "**Node down (вузол зник):** контейнер зупинено (`docker stop`) → сервіс знімає реєстрацію в Consul, ціль "
    "зникає з Prometheus → `InstanceMissing` [critical] за 33 с → тікет «1 instance(s) missing from the "
    "registry»; після `docker start` інстанс зареєструвався знову, алерт розв'язано, тікет закрито;",
    "**Replication lag:** зупинено RabbitMQ → API продовжує приймати зміни (outbox, ЛР3), але події не "
    "доставляються → `ReplicationLag` по кожному сервісу-продюсеру → 5 тікетів, з яких 4 скорельовано з "
    "першим (один запит до LLM); після запуску брокера outbox розвантажився, алерти розв'язано (рис. 12). "
    "Загалом за прогін створено 10 тікетів, усі закрито автоматично.",
]))
a(("img", IMG + "t6_timeline.png", "Хронологія сценаріїв: алерт → n8n → тікет → авто-дія → розв'язання", 17))
a(("img", SH + "prom_alerts.png", "Prometheus: алерт HighLatencyP99 у стані firing", 16))
a(("img", SH + "grafana_latency.png", "Дашборд під час спайку latency на одному інстансі", 17))
a(("img", SH + "grafana_down.png", "Дашборд під час падіння інстансу (node down)", 17))
a(("img", SH + "grafana_lag.png", "Replication lag: накопичення подій в outbox при недоступному брокері", 16))
a(("img", SH + "tickets.png", "Тікети, створені n8n з алертів: AI-тріаж, авто-дія, час закриття", 17))
a(("img", SH + "n8n_executions.png", "Виконання workflow n8n", 16))

a(("hc", "Висновки"))
a(("p", "У роботі систему мікросервісів обліку носіння протеза доповнено повним стеком спостережуваності. "
        "**Метрики** (Prometheus) збираються з усіх інстансів, знайдених через Consul: latency p50/p95/p99, "
        "throughput і error rate для coordinator (gateway) та кожного шарда, метрики replication lag (outbox, "
        "черги) і бізнес-метрики. **Логи** структуровані (JSON) і централізовані в Loki, кожен рядок містить "
        "`trace_id`, тож запит можна відстежити через усі сервіси. **Трасування** OpenTelemetry → Jaeger охоплює "
        "HTTP, SQL і асинхронну частину: контекст переноситься через outbox і заголовки AMQP, тому одна траса "
        "показує весь шлях від запиту до реакції учасника саги. **Дашборд** Grafana показує здоров'я кластера, "
        "latency, розподіл навантаження між шардами та відставання реплікації подій."))
a(("p", "**Алерти** на node down, високу p99 latency, частку помилок і replication lag через Alertmanager "
        "надходять у **n8n**, де workflow автоматично створює інцидент-тікет, отримує AI-тріаж від LLM, для спайку "
        "latency самостійно виконує дію над деградованим інстансом (на стенді – скидання ін'єкції як імітація "
        "відкату) і закриває тікет після розв'язання алерту. "
        "Експерименти під навантаженням показали повний цикл AIOps: виявлення → тікет → діагностика → "
        "автоматична дія → підтвердження відновлення. Кореляція алертів скорочує кількість запитів до LLM до "
        "одного на інцидент, а обмеження ресурсів (Ollama – 2 CPU, Jaeger – ліміт трас) не дає засобам "
        "спостереження й діагностики погіршити роботу самої системи. Обмеження стенда – LLM-тріаж на CPU займає "
        "секунди–десятки секунд, "
        "а для продакшену варто додати довготривале зберігання метрик (Thanos/Mimir), sampling трас, "
        "SLO-орієнтовані алерти (burn rate) і підтвердження людиною для ризикованих автоматичних дій."))
