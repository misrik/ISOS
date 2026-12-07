# -*- coding: utf-8 -*-
import json
from pathlib import Path

IMG = "img6/"
O = Path(__file__).parent / "out6"

METRICS_CODE = """HTTP_LATENCY = Histogram("http_server_request_duration_seconds", "Тривалість обробки HTTP-запиту",
                         ["method", "route", "status"],
                         buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0))
HTTP_REQUESTS = Counter("http_server_requests", "Кількість HTTP-запитів", ["method", "route", "status"])
OUTBOX_OLDEST = Gauge("outbox_oldest_pending_seconds", "Вік найстаршої невідправленої події")
OUTBOX_LAG    = Histogram("outbox_publish_lag_seconds", "Запис в outbox -> підтвердження брокером")
EVENTS_CONSUMED = Counter("events_consumed", "Спожиті повідомлення", ["queue", "type", "result"])
BUSINESS = Counter("business_events", "Бізнес-події", ["event"])  # saga_completed, discomfort_severe …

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

ALERTS = """- alert: InstanceDown                 # node down
  expr: up{job!~"prometheus|rabbitmq"} == 0
  for: 10s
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
        "(OTLP), n8n, Ollama (LLM з ЛР4 для AI-тріажу) та сервіс тікетів `incident-tracker`. Схему наведено на "
        "рис. 1; уся система (23 контейнери) розгортається командою `WEAR=3 PROFILE=2 ./deploy.sh`."))
a(("img", IMG + "d6_arch.png", "Архітектура спостережуваності та автоматичної реакції на інциденти", 17))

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
   ["Сервіс", "p50, мс", "p95, мс", "p99, мс", "req/s", "5xx"], "LATENCY_ROWS", [5.6, 2.0, 2.0, 2.0, 2.0, 2.0]))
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
a(("img", IMG + "jaeger_trace.png", "Розподілена траса POST /api/wear-sessions у Jaeger (HTTP, SQL, outbox, RabbitMQ)", 17))

a(("task", "1c. Дашборд ключових метрик"))
a(("p", "Дашборд Grafana «Prosthesis – SOA observability» провіжиниться з коду (`infra/grafana/gen_dashboard.py`; "
        "джерела даних Prometheus, Loki і Jaeger – з `provisioning`). Розділи: **Cluster health** – кількість "
        "здорових і недоступних інстансів, активні алерти, стан `up` кожного інстансу в часі; **Latency і "
        "throughput** – p50/p95/p99 coordinator, p99 шардів за сервісами та інстансами, req/s, error rate; "
        "**Shard distribution** – розподіл запитів між інстансами wear-tracking і patient-profile; **Replication "
        "lag** – вік найстаршої події в outbox, p95 затримки публікації, глибина черг RabbitMQ; **Business** – "
        "доменні події за хвилину і журнал помилок з Loki. Дашборд у нормальному режимі – на рис. 6."))
a(("img", IMG + "grafana_ok.png", "Дашборд Grafana під навантаженням (нормальний режим)", 17))

a(("task", "1d. Алерти на критичні події"))
a(("p", "Правила алертів Prometheus (`infra/prometheus/alerts.yml`) перевіряються кожні 5 с; Alertmanager групує "
        "алерти за назвою, сервісом та інстансом і надсилає їх (разом із повідомленнями про розв'язання) у "
        "webhook n8n:"))
a(("code", ALERTS))

a(("task", "2. n8n: агентна автоматична реакція на інциденти"))
a(("p", "Workflow «AIOps: incident response» зберігається як код (`infra/n8n/gen_workflow.py` → JSON) і "
        "автоматично імпортується та активується під час запуску контейнера n8n (`n8n import:workflow`, "
        "`update:workflow --active=true`). Кроки workflow (рис. 7):"))
a(("ol", [
    "**Alertmanager webhook** – приймає POST від Alertmanager і одразу відповідає 200;",
    "**Normalize alerts** (Code) – розбиває групу на окремі алерти: fingerprint, статус, назва, severity, сервіс, "
    "контейнер, адреса інстансу, summary/description, startsAt;",
    "**Firing?** (IF) – нові алерти йдуть на тріаж, розв'язані – на закриття тікета;",
    "**AI triage** – запит до LLM (Qwen2.5-3B в Ollama): 2 речення про ймовірну причину і перший крок "
    "діагностики. Збій LLM не блокує процес (`onError: continueRegularOutput`) – тікет створюється з позначкою;",
    "**Create ticket** – POST у `incident-tracker` (аналог Jira): тікет INC-N з severity, сервісом, інстансом, "
    "описом і результатом AI-тріажу; ідемпотентність – за fingerprint і startsAt алерту;",
    "**HighLatencyP99? → Auto-rollback** – для спайку latency виконується автоматична дія: відкат деградації "
    "конкретного інстансу (`POST /chaos` з нульовою затримкою за адресою з мітки `instance`), після чого тікет "
    "доповнюється записом про виконану дію;",
    "**Slack configured? → Notify Slack** – якщо задано `SLACK_WEBHOOK_URL`, публікується повідомлення в канал;",
    "**Close ticket** – при `status=resolved` тікет закривається з часом розв'язання.",
]))
a(("img", IMG + "n8n_workflow.png", "Workflow n8n «AIOps: incident response»", 17))
a(("p", "Для перевірки використано ін'єкцію деградації: кожен сервіс має захищений токеном ендпоінт `/chaos` "
        "(доступний лише у внутрішній мережі), що додає затримку чи помилки конкретному інстансу "
        "(`scripts/chaos.py`). Сценарії виконано під постійним навантаженням 10 запитів/с, хронологію наведено "
        "на рис. 8:"))
a(("ul", [
    "**Спайк latency:** інстансу wear-tracking-service-2 додано затримку 900 мс → p99 цього шарда перевищив "
    "500 мс → `HighLatencyP99` → n8n створив тікет, LLM виконала тріаж, workflow автоматично відкотив деградацію "
    "→ latency повернулася до норми, алерт розв'язано, тікет закрито автоматично (рис. 9–10);",
    "**Node down:** контейнер wear-tracking-service-3 призупинено (`docker pause`) → `up == 0` → `InstanceDown` "
    "[critical] → тікет; балансувальник ЛР2 виключив інстанс, тому запити користувачів не постраждали "
    "(рис. 11); після відновлення тікет закрито;",
    "**Replication lag:** зупинено RabbitMQ → API продовжує приймати зміни (outbox, ЛР3), але події не "
    "доставляються → `ReplicationLag` по кожному сервісу-продюсеру → тікети; після запуску брокера outbox "
    "розвантажився, алерти розв'язано (рис. 12).",
]))
a(("img", IMG + "t6_timeline.png", "Хронологія сценаріїв: алерт → n8n → тікет → авто-дія → розв'язання", 17))
a(("img", IMG + "prom_alerts.png", "Prometheus: алерт HighLatencyP99 у стані firing", 16))
a(("img", IMG + "grafana_latency.png", "Дашборд під час спайку latency на одному інстансі", 17))
a(("img", IMG + "grafana_down.png", "Дашборд під час падіння інстансу (node down)", 17))
a(("img", IMG + "grafana_lag.png", "Replication lag: накопичення подій в outbox при недоступному брокері", 16))
a(("img", IMG + "tickets.png", "Тікети, створені n8n з алертів: AI-тріаж, авто-дія, час закриття", 17))
a(("img", IMG + "n8n_executions.png", "Виконання workflow n8n", 16))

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
        "latency самостійно виконує відкат деградованого інстансу і закриває тікет після розв'язання алерту. "
        "Експерименти під навантаженням показали повний цикл AIOps: виявлення → тікет → діагностика → "
        "автоматична дія → підтвердження відновлення. Обмеження стенда – LLM-тріаж на CPU займає десятки секунд, "
        "а для продакшену варто додати довготривале зберігання метрик (Thanos/Mimir), sampling трас, "
        "SLO-орієнтовані алерти (burn rate) і підтвердження людиною для ризикованих автоматичних дій."))
