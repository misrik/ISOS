"""Спільна бібліотека для всіх мікросервісів системи обліку носіння протеза.

Містить:
  * Discovery  – реєстрація інстансу в Consul та клієнтський балансувальник (round-robin)
  * Bus        – публікація / споживання доменних подій через RabbitMQ (topic exchange)
  * create_app – фабрика FastAPI-застосунку з /health, /chain, X-Served-By
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import os
import socket
import time
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Awaitable, Callable

import aio_pika
import asyncpg
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response as RawResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from common.security import authorize, current_authorization

SERVICE_NAME = os.environ["SERVICE_NAME"]
PORT = int(os.getenv("PORT", "8000"))
CONSUL_URL = os.getenv("CONSUL_URL", "http://consul:8500")
RABBIT_URL = os.getenv("RABBIT_URL", "amqp://guest:guest@rabbitmq:5672/")
DATABASE_URL = os.getenv("DATABASE_URL")
CHAIN_NEXT = os.getenv("CHAIN_NEXT")  # наступний сервіс у демонстраційному ланцюжку /chain
UPSTREAM_TIMEOUT = float(os.getenv("UPSTREAM_TIMEOUT", "2"))  # таймаут синхронного виклику, с
# Демонстраційний годинник: скільки реальних секунд триває одна «доменна» хвилина
SECONDS_PER_MINUTE = float(os.getenv("DEMO_SECONDS_PER_MINUTE", "60"))

EXCHANGE = "prosthesis.events"
DLX = "prosthesis.dlx"                      # topic: dead-letter зберігає оригінальний routing key
DEAD_LETTER_QUEUE = "prosthesis.dead-letter"  # загальна черга для моніторингу (binding "#")
OUTBOX_POLL_SECONDS = float(os.getenv("OUTBOX_POLL_SECONDS", "0.2"))

# Таблиці Transactional Outbox / Inbox – додаються до схеми кожного сервісу
OUTBOX_INBOX_SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    id           uuid PRIMARY KEY,               -- = eventId
    routing_key  text NOT NULL,
    payload      jsonb NOT NULL,                 -- повний конверт події
    created_at   timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,                    -- NULL = ще не відправлено в брокер
    attempts     int NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_outbox_pending ON outbox(created_at) WHERE published_at IS NULL;
CREATE TABLE IF NOT EXISTS inbox (
    message_id   uuid PRIMARY KEY,               -- eventId отриманого повідомлення
    routing_key  text NOT NULL,
    queue        text NOT NULL,
    received_at  timestamptz NOT NULL DEFAULT now(),
    processed_by text NOT NULL
);
"""

INSTANCE = socket.gethostname()[:12]
WHO = f"{SERVICE_NAME}@{INSTANCE}"

from common import observability as obs   # noqa: E402

obs.setup_logging(SERVICE_NAME, INSTANCE)    # ЛР6: JSON-логи з trace_id
obs.setup_tracing(SERVICE_NAME, INSTANCE)    # ЛР6: OpenTelemetry -> Jaeger
log = logging.getLogger(SERVICE_NAME)


def now() -> datetime:
    return datetime.now(timezone.utc).astimezone()  # локальний час контейнера (TZ)


def to_json(value: Any) -> Any:
    """Перетворює asyncpg.Record / UUID / datetime у JSON-сумісні значення."""
    if isinstance(value, asyncpg.Record):
        return {k: to_json(v) for k, v in value.items()}
    if isinstance(value, dict):
        return {k: to_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_json(v) for v in value]
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (bytes, bytearray)):
        return value.decode(errors="replace")
    return value


# --------------------------------------------------------------------------- discovery
class Discovery:
    """Реєстрація в Consul + client-side load balancing (round-robin по healthy-інстансах)."""

    CACHE_TTL = 2.0

    def __init__(self) -> None:
        self.http = httpx.AsyncClient(timeout=UPSTREAM_TIMEOUT)
        self.ip = socket.gethostbyname(socket.gethostname())
        self.service_id = f"{SERVICE_NAME}-{INSTANCE}"
        self._cache: dict[str, tuple[float, list[tuple[str, str, int]]]] = {}
        self._rr: dict[str, itertools.count] = {}

    async def register(self) -> None:
        payload = {
            "ID": self.service_id,
            "Name": SERVICE_NAME,
            "Address": self.ip,
            "Port": PORT,
            "Tags": ["fastapi", "prosthesis"],
            "Meta": {"instance": INSTANCE},
            "Check": {
                "HTTP": f"http://{self.ip}:{PORT}/health",
                "Interval": "5s",
                "Timeout": "2s",
                "DeregisterCriticalServiceAfter": os.getenv("CONSUL_DEREGISTER_AFTER", "30s"),
            },
        }
        for attempt in range(60):
            try:
                r = await self.http.put(f"{CONSUL_URL}/v1/agent/service/register", json=payload)
                r.raise_for_status()
                log.info("Consul: зареєстровано %s за адресою %s:%s", self.service_id, self.ip, PORT)
                return
            except Exception as exc:  # consul ще не готовий
                log.warning("Consul недоступний (%s), спроба %d", type(exc).__name__, attempt + 1)
                await asyncio.sleep(2)
        raise RuntimeError("cannot register in Consul")

    async def keep_registered(self, period: float = 10.0) -> None:
        """Anti-entropy: якщо Consul зняв інстанс (наприклад, після тривалого збою),
        інстанс після відновлення сам повертається в реєстр."""
        while True:
            await asyncio.sleep(period)
            try:
                r = await self.http.get(f"{CONSUL_URL}/v1/agent/service/{self.service_id}")
                if r.status_code == 404:
                    log.warning("Consul: інстанс відсутній у реєстрі -> повторна реєстрація")
                    await self.register()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("Consul keepalive: %s", type(exc).__name__)

    async def deregister(self) -> None:
        try:
            await self.http.put(f"{CONSUL_URL}/v1/agent/service/deregister/{self.service_id}")
            log.info("Consul: знято з реєстрації %s", self.service_id)
        except Exception:
            pass

    async def instances(self, name: str, fresh: bool = False) -> list[tuple[str, str, int]]:
        cached = self._cache.get(name)
        if cached and not fresh and time.monotonic() - cached[0] < self.CACHE_TTL:
            return cached[1]
        r = await self.http.get(f"{CONSUL_URL}/v1/health/service/{name}", params={"passing": "true"})
        r.raise_for_status()
        found = sorted(
            (e["Service"]["ID"], e["Service"]["Address"], e["Service"]["Port"]) for e in r.json()
        )
        self._cache[name] = (time.monotonic(), found)
        return found

    async def call(self, name: str, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """Синхронний виклик іншого сервісу: discovery -> вибір інстансу round-robin -> HTTP.
        Якщо інстанс не відповідає, запит повторюється на наступному (простий failover)."""
        found = await self.instances(name)
        if not found:
            raise HTTPException(503, f"Немає доступних інстансів {name}")
        counter = self._rr.setdefault(name, itertools.count())
        start = next(counter)
        last_error: Exception | None = None
        auth = current_authorization.get()
        if auth:   # token relay: синхронний виклик іде з токеном користувача
            kwargs["headers"] = {**(kwargs.get("headers") or {}), "authorization": auth}
        for i in range(min(len(found), 3)):
            sid, addr, port = found[(start + i) % len(found)]
            t0 = time.perf_counter()
            try:
                resp = await self.http.request(method, f"http://{addr}:{port}{path}", **kwargs)
            except httpx.TransportError as exc:
                log.warning("HTTP %s %s: інстанс %s недоступний (%s) -> наступний", method, name, sid, type(exc).__name__)
                self._cache.pop(name, None)
                last_error = exc
                continue
            obs.UPSTREAM_LATENCY.labels(name, str(resp.status_code)).observe(time.perf_counter() - t0)
            log.info(
                "HTTP %s %s%s -> %s (%s:%s) = %d за %.0f мс",
                method, name, path, sid, addr, port, resp.status_code, (time.perf_counter() - t0) * 1000,
            )
            return resp
        raise HTTPException(503, f"{name} недоступний: {last_error}")


# --------------------------------------------------------------------------- messaging
Handler = Callable[[dict, "asyncpg.Connection | None"], Awaitable[None]]


def make_event(routing_key: str, data: dict) -> dict:
    return {
        "eventId": str(uuid.uuid4()),
        "type": routing_key,
        "occurredAt": now().isoformat(),
        "source": WHO,
        "data": to_json(data),
    }


async def outbox_add(conn: "asyncpg.Connection", routing_key: str, data: dict) -> dict:
    """Transactional Outbox: подія записується в таблицю outbox ТІЄЮ САМОЮ транзакцією,
    що й зміна бізнес-даних. Або зберігається і те, і інше, або нічого."""
    event = make_event(routing_key, data)
    event["_trace"] = obs.inject_context()     # ЛР6: traceparent переживає асинхронну межу outbox
    await conn.execute(
        "INSERT INTO outbox(id, routing_key, payload) VALUES($1,$2,$3::jsonb)",
        uuid.UUID(event["eventId"]), routing_key, json.dumps(event, ensure_ascii=False),
    )
    log.info("OUTBOX: записано [%s] eventId=%s (в транзакції)", routing_key, event["eventId"][:8])
    return event


async def outbox_relay(db: "asyncpg.Pool", bus: "Bus") -> None:
    """Message relay: вичитує невідправлені записи outbox і публікує їх у RabbitMQ.
    FOR UPDATE SKIP LOCKED – кілька інстансів сервісу не відправлять один запис двічі.
    Якщо брокер недоступний – транзакція відкочується, записи лишаються в outbox."""
    broker_down = False
    while True:
        sent = 0
        try:
            async with db.acquire() as conn, conn.transaction():
                rows = await conn.fetch(
                    """SELECT id, routing_key, payload, created_at FROM outbox
                       WHERE published_at IS NULL ORDER BY created_at
                       FOR UPDATE SKIP LOCKED LIMIT 100"""
                )
                for r in rows:
                    event = json.loads(r["payload"])
                    tok = obs.attach(obs.extract_context(event.get("_trace")))
                    try:
                        with obs.tracer.start_as_current_span(f"publish {r['routing_key']}",
                                                              kind=obs.trace.SpanKind.PRODUCER) as sp:
                            sp.set_attribute("messaging.system", "rabbitmq")
                            sp.set_attribute("messaging.destination.name", EXCHANGE)
                            sp.set_attribute("messaging.message.id", str(r["id"]))
                            await asyncio.wait_for(bus.publish_event(event), 5)
                    finally:
                        obs.detach(tok)
                    await conn.execute(
                        "UPDATE outbox SET published_at=now(), attempts=attempts+1 WHERE id=$1", r["id"])
                    lag = (now() - r["created_at"]).total_seconds() * 1000
                    obs.OUTBOX_LAG.observe(lag / 1000)
                    log.info("OUTBOX relay: [%s] %s відправлено, затримка %.0f мс",
                             r["routing_key"], str(r["id"])[:8], lag)
                    sent += 1
            if broker_down:
                log.info("OUTBOX relay: брокер знову доступний")
                broker_down = False
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not broker_down:
                log.warning("OUTBOX relay: брокер недоступний (%s), записи лишаються в outbox",
                            type(exc).__name__)
            broker_down = True
            await asyncio.sleep(2)
            continue
        if not sent:
            await asyncio.sleep(OUTBOX_POLL_SECONDS)


class Bus:
    """Асинхронна комунікація через RabbitMQ: topic exchange + durable черги + dead-letter."""

    def __init__(self) -> None:
        self.connection: aio_pika.abc.AbstractConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None
        self._consumers: list[tuple] = []       # для повторної підписки після перепідключення
        self._supervisor: asyncio.Task | None = None

    async def supervise(self) -> None:
        """Нагляд за з'єднанням: після перезапуску брокера перепідключається
        і заново підписує всі споживачі (вбудоване відновлення aio-pika не завжди спрацьовує)."""
        while True:
            await asyncio.sleep(2)
            if self.connection is not None and not self.connection.is_closed \
                    and self.channel is not None and not self.channel.is_closed:
                continue
            log.warning("RabbitMQ: з'єднання втрачено -> перепідключення")
            try:
                await self.connect(attempts=1)
                for args in self._consumers:
                    await self._consume(*args)
                log.info("RabbitMQ: з'єднання відновлено, споживачів підписано: %d", len(self._consumers))
            except Exception as exc:
                log.warning("RabbitMQ: брокер ще недоступний (%s)", type(exc).__name__)
                self.connection = None

    async def connect(self, attempts: int = 60) -> None:
        for attempt in range(attempts):
            try:
                self.connection = await aio_pika.connect(RABBIT_URL, timeout=5)
                break
            except Exception as exc:
                log.warning("RabbitMQ недоступний (%s), спроба %d", type(exc).__name__, attempt + 1)
                await asyncio.sleep(2)
        else:
            raise RuntimeError("cannot connect to RabbitMQ")
        if self._supervisor is None:
            self._supervisor = asyncio.create_task(self.supervise())
        self.channel = await self.connection.channel()   # publisher confirms увімкнено за замовчуванням
        await self.channel.set_qos(prefetch_count=10)
        self.exchange = await self.channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
        self.dlx = await self.channel.declare_exchange(DLX, aio_pika.ExchangeType.TOPIC, durable=True)
        dlq = await self.channel.declare_queue(DEAD_LETTER_QUEUE, durable=True)
        await dlq.bind(self.dlx, "#")
        log.info("RabbitMQ: підключено, exchange=%s (topic)", EXCHANGE)

    async def publish(self, routing_key: str, data: dict) -> dict:
        """Пряма публікація (без outbox) – залишено лише для службових випадків."""
        event = make_event(routing_key, data)
        await self.publish_event(event)
        return event

    async def publish_event(self, event: dict) -> None:
        """Публікація готового конверта; channel працює з publisher confirms,
        тому await завершується лише після підтвердження брокером."""
        assert self.exchange is not None
        routing_key = event["type"]
        await self.exchange.publish(
            aio_pika.Message(
                json.dumps(event, ensure_ascii=False).encode(),
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                message_id=event["eventId"],
                headers=obs.inject_context(),          # W3C traceparent у заголовках AMQP
            ),
            routing_key=routing_key,
        )
        log.info("AMQP publish -> %s [%s] eventId=%s", EXCHANGE, routing_key, event["eventId"][:8])

    async def consume(self, queue_name: str, bindings: list[str], handler: Handler,
                      db: "asyncpg.Pool | None" = None, exchange: str = "events") -> None:
        self._consumers.append((queue_name, bindings, handler, db, exchange))
        await self._consume(queue_name, bindings, handler, db, exchange)

    async def _consume(self, queue_name: str, bindings: list[str], handler: Handler,
                       db: "asyncpg.Pool | None" = None, exchange: str = "events") -> None:
        """Споживання черги. Якщо передано db – Transactional Inbox: id повідомлення
        записується в таблицю inbox у тій самій транзакції, що й зміни обробника;
        дублікат (повторна доставка at-least-once) розпізнається і лише підтверджується.
        Помилка обробника -> відкат транзакції -> nack(requeue=False) -> DLX."""
        assert self.channel is not None and self.exchange is not None
        if exchange == "dlx":   # черга для «мертвих» повідомлень іншого сервісу
            queue = await self.channel.declare_queue(queue_name, durable=True)
            source = self.dlx
        else:
            queue = await self.channel.declare_queue(
                queue_name, durable=True, arguments={"x-dead-letter-exchange": DLX}
            )
            source = self.exchange
        for key in bindings:
            await queue.bind(source, key)

        async def on_message(message: aio_pika.abc.AbstractIncomingMessage) -> None:
            event = json.loads(message.body)
            event["_meta"] = {"queue": queue_name, "x-death": to_json(message.headers.get("x-death"))}
            carrier = {k: (v.decode() if isinstance(v, bytes) else v) for k, v in (message.headers or {}).items()
                       if k in ("traceparent", "tracestate")}
            tok = obs.attach(obs.extract_context(carrier or event.get("_trace")))
            span_cm = obs.tracer.start_as_current_span(f"consume {event.get('type')}",
                                                       kind=obs.trace.SpanKind.CONSUMER)
            span = span_cm.__enter__()
            span.set_attribute("messaging.system", "rabbitmq")
            span.set_attribute("messaging.source.name", queue_name)
            span.set_attribute("messaging.message.id", str(event.get("eventId")))
            result = "ok"
            log.info(
                "AMQP consume <- %s [%s] eventId=%s від %s",
                queue_name, event.get("type"), str(event.get("eventId"))[:8], event.get("source"),
            )
            try:
                if db is None:
                    await handler(event, None)
                else:
                    async with db.acquire() as conn, conn.transaction():
                        fresh = await conn.fetchval(
                            """INSERT INTO inbox(message_id, routing_key, queue, processed_by)
                               VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING RETURNING message_id""",
                            uuid.UUID(event["eventId"]), event["type"], queue_name, WHO,
                        )
                        if fresh is None:
                            result = "duplicate"
                            log.info("INBOX: дублікат eventId=%s проігноровано", event["eventId"][:8])
                        else:
                            await handler(event, conn)
                await message.ack()
            except Exception as exc:
                result = "dead-lettered"
                span.record_exception(exc)
                span.set_status(obs.trace.Status(obs.trace.StatusCode.ERROR, str(exc)))
                log.error("Помилка обробки [%s] eventId=%s: %s -> nack, повідомлення йде в DLQ",
                          event.get("type"), str(event.get("eventId"))[:8], exc)
                await message.nack(requeue=False)
            finally:
                obs.EVENTS_CONSUMED.labels(queue_name, event.get("type", "?"), result).inc()
                span_cm.__exit__(None, None, None)
                obs.detach(tok)

        await queue.consume(on_message)
        log.info("RabbitMQ: споживаю чергу %s, bindings=%s", queue_name, bindings)


# --------------------------------------------------------------------------- app factory
class Service:
    def __init__(self) -> None:
        self.discovery = Discovery()
        self.bus = Bus()
        self.db: asyncpg.Pool | None = None


async def _connect_db(schema: str | None) -> asyncpg.Pool:
    for attempt in range(60):
        try:
            pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
            break
        except Exception as exc:
            log.warning("PostgreSQL недоступний (%s), спроба %d", type(exc).__name__, attempt + 1)
            await asyncio.sleep(2)
    else:
        raise RuntimeError("cannot connect to PostgreSQL")
    async with pool.acquire() as conn, conn.transaction():
        # advisory lock: кілька інстансів одночасно не створюватимуть схему
        await conn.execute("SELECT pg_advisory_xact_lock(4242)")
        await conn.execute((schema or "") + OUTBOX_INBOX_SCHEMA)
    return pool


def create_app(
    title: str,
    *,
    schema: str | None = None,
    use_db: bool = True,
    use_bus: bool = True,
    on_startup: Callable[[Service], Awaitable[None]] | None = None,
) -> tuple[FastAPI, Service]:
    svc = Service()
    background: list[asyncio.Task] = []

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if use_db:
            svc.db = await _connect_db(schema)
        if use_bus:
            await svc.bus.connect()
        if use_bus and use_db:
            background.append(asyncio.create_task(outbox_relay(svc.db, svc.bus)))
        if on_startup:
            result = await on_startup(svc)
            if isinstance(result, asyncio.Task):
                background.append(result)
        await svc.discovery.register()
        background.append(asyncio.create_task(svc.discovery.keep_registered()))
        yield
        await svc.discovery.deregister()
        for task in background:
            task.cancel()
        if svc.bus._supervisor:
            svc.bus._supervisor.cancel()
        if svc.bus.connection and not svc.bus.connection.is_closed:
            await svc.bus.connection.close()
        if svc.db:
            await svc.db.close()

    app = FastAPI(title=title, lifespan=lifespan)
    obs.instrument_app(app)

    @app.middleware("http")
    async def served_by(request: Request, call_next):
        # ЛР5 Zero Trust: кожен сервіс сам перевіряє JWT і scope (gateway – не єдиний рубіж)
        if title != "edge-gateway":
            try:
                authorize(request.method, request.url.path, request.headers.get("authorization"))
            except HTTPException as e:
                return JSONResponse(e.detail, status_code=e.status_code, headers=e.headers)
        token = current_authorization.set(request.headers.get("authorization"))
        t0 = time.perf_counter()
        try:
            if request.url.path not in ("/health", "/metrics", "/chaos") and await obs.chaos_effect():
                response = JSONResponse({"detail": "chaos: injected failure"}, status_code=500)
            else:
                response = await call_next(request)
        finally:
            current_authorization.reset(token)
        route = request.scope.get("route")
        tpl = getattr(route, "path", "unmatched")
        if tpl not in ("/metrics", "/health"):
            dur = time.perf_counter() - t0
            obs.HTTP_LATENCY.labels(request.method, tpl, str(response.status_code)).observe(dur)
            obs.HTTP_REQUESTS.labels(request.method, tpl, str(response.status_code)).inc()
        response.headers.setdefault("X-Served-By", WHO)
        tid = obs.current_trace_id()
        if tid:
            response.headers.setdefault("X-Trace-Id", tid)
        return response

    @app.get("/metrics")
    async def metrics():
        if svc.db is not None:
            try:
                r = await svc.db.fetchrow(
                    """SELECT count(*) AS n, coalesce(extract(epoch FROM now() - min(created_at)), 0) AS age
                       FROM outbox WHERE published_at IS NULL""")
                obs.OUTBOX_PENDING.set(r["n"])
                obs.OUTBOX_OLDEST.set(float(r["age"]))
            except Exception:
                pass
        return RawResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.post("/chaos")
    async def chaos(body: dict, request: Request):
        """Ін'єкція деградації інстансу (для перевірки алертів і авто-відкату). Захищено токеном."""
        if not os.getenv("CHAOS_TOKEN") or request.headers.get("x-chaos-token") != os.getenv("CHAOS_TOKEN"):
            return JSONResponse({"detail": "forbidden"}, status_code=403)
        obs.CHAOS["delay_ms"] = int(body.get("delay_ms", 0))
        obs.CHAOS["error_rate"] = float(body.get("error_rate", 0))
        log.warning("CHAOS: встановлено %s", obs.CHAOS)
        return {"instance": INSTANCE, **obs.CHAOS}

    @app.get("/health")
    async def health():
        return {"status": "UP", "service": SERVICE_NAME, "instance": INSTANCE}

    if use_db:
        @app.get("/outbox/stats")
        async def outbox_stats():
            r = await svc.db.fetchrow(
                """SELECT count(*) FILTER (WHERE published_at IS NULL) AS pending,
                          count(*) FILTER (WHERE published_at IS NOT NULL) AS published,
                          coalesce(extract(epoch FROM now() - min(created_at)
                                   FILTER (WHERE published_at IS NULL)), 0) AS oldest_pending_s,
                          coalesce(avg(extract(epoch FROM published_at - created_at)) * 1000, 0) AS avg_lag_ms
                   FROM outbox""")
            inbox = await svc.db.fetchval("SELECT count(*) FROM inbox")
            return {"service": SERVICE_NAME, "instance": INSTANCE, "pending": r["pending"],
                    "published": r["published"], "oldestPendingSec": round(float(r["oldest_pending_s"]), 1),
                    "avgLagMs": round(float(r["avg_lag_ms"]), 1), "inboxProcessed": inbox}

    @app.get("/chain")
    async def chain(msg: str):
        """Демонстрація синхронної взаємодії: кожен сервіс дописує себе до рядка
        і викликає наступний сервіс ланцюжка (знайдений через Consul)."""
        msg = f"{msg} -> {SERVICE_NAME}[{INSTANCE}]"
        hop = {"service": SERVICE_NAME, "instance": INSTANCE, "ip": svc.discovery.ip,
               "protocol": "HTTP/1.1 GET /chain", "at": now().isoformat(timespec="milliseconds")}
        if CHAIN_NEXT:
            resp = await svc.discovery.call(CHAIN_NEXT, "GET", "/chain", params={"msg": msg})
            body = resp.json()
            body["hops"].insert(0, hop)
            return body
        return {"msg": msg, "hops": [hop]}

    return app, svc
