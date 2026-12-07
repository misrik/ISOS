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

SERVICE_NAME = os.environ["SERVICE_NAME"]
PORT = int(os.getenv("PORT", "8000"))
CONSUL_URL = os.getenv("CONSUL_URL", "http://consul:8500")
RABBIT_URL = os.getenv("RABBIT_URL", "amqp://guest:guest@rabbitmq:5672/")
DATABASE_URL = os.getenv("DATABASE_URL")
CHAIN_NEXT = os.getenv("CHAIN_NEXT")
UPSTREAM_TIMEOUT = float(os.getenv("UPSTREAM_TIMEOUT", "2"))
SECONDS_PER_MINUTE = float(os.getenv("DEMO_SECONDS_PER_MINUTE", "60"))

EXCHANGE = "prosthesis.events"
DLX = "prosthesis.dlx"
DEAD_LETTER_QUEUE = "prosthesis.dead-letter"
OUTBOX_POLL_SECONDS = float(os.getenv("OUTBOX_POLL_SECONDS", "0.2"))

OUTBOX_INBOX_SCHEMA = """
CREATE TABLE IF NOT EXISTS outbox (
    id           uuid PRIMARY KEY,               -- = eventId
    routing_key  text NOT NULL,
    payload      jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    attempts     int NOT NULL DEFAULT 0,         -- publish attempts, counted even when the attempt fails
    locked_until timestamptz,                    -- lease of the relay instance that took the record
    last_error   text                            -- why the last attempt failed
);
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS locked_until timestamptz;
ALTER TABLE outbox ADD COLUMN IF NOT EXISTS last_error text;
CREATE INDEX IF NOT EXISTS ix_outbox_pending ON outbox(created_at) WHERE published_at IS NULL;
CREATE TABLE IF NOT EXISTS inbox (
    message_id   uuid PRIMARY KEY,
    routing_key  text NOT NULL,
    queue        text NOT NULL,
    received_at  timestamptz NOT NULL DEFAULT now(),
    processed_by text NOT NULL
);
"""

INSTANCE = socket.gethostname()[:12]
WHO = f"{SERVICE_NAME}@{INSTANCE}"

logging.basicConfig(
    level=logging.INFO,
    format=f"%(asctime)s [{WHO}] %(message)s",
    datefmt="%H:%M:%S",
)
for noisy in ("httpx", "aio_pika", "aiormq", "uvicorn.access"):
    logging.getLogger(noisy).setLevel(logging.WARNING)
log = logging.getLogger(SERVICE_NAME)


def now() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def to_json(value: Any) -> Any:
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
# A request may be repeated on another instance only if repeating it cannot apply it twice.
IDEMPOTENT = {"GET", "HEAD", "OPTIONS", "PUT", "DELETE"}
NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)   # the request never reached the instance


class Discovery:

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
                "DeregisterCriticalServiceAfter": "30s",
            },
        }
        for attempt in range(60):
            try:
                r = await self.http.put(f"{CONSUL_URL}/v1/agent/service/register", json=payload)
                r.raise_for_status()
                log.info("Consul: registered %s at %s:%s", self.service_id, self.ip, PORT)
                return
            except Exception as exc:
                log.warning("Consul unavailable (%s), attempt %d", type(exc).__name__, attempt + 1)
                await asyncio.sleep(2)
        raise RuntimeError("cannot register in Consul")

    async def keep_registered(self, period: float = 10.0) -> None:
        while True:
            await asyncio.sleep(period)
            try:
                r = await self.http.get(f"{CONSUL_URL}/v1/agent/service/{self.service_id}")
                if r.status_code == 404:
                    log.warning("Consul: instance missing from registry -> re-registering")
                    await self.register()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("Consul keepalive: %s", type(exc).__name__)

    async def deregister(self) -> None:
        try:
            await self.http.put(f"{CONSUL_URL}/v1/agent/service/deregister/{self.service_id}")
            log.info("Consul: deregistered %s", self.service_id)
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
        found = await self.instances(name)
        if not found:
            raise HTTPException(503, f"No available instances of {name}")
        counter = self._rr.setdefault(name, itertools.count())
        start = next(counter)
        last_error: Exception | None = None
        for i in range(min(len(found), 3)):
            sid, addr, port = found[(start + i) % len(found)]
            t0 = time.perf_counter()
            try:
                resp = await self.http.request(method, f"http://{addr}:{port}{path}", **kwargs)
            except httpx.TransportError as exc:
                self._cache.pop(name, None)
                if not isinstance(exc, NOT_SENT) and method.upper() not in IDEMPOTENT:
                    # e.g. ReadTimeout on POST: the instance may be slow, not dead, and may already have
                    # written the data - a retry on another instance could create a duplicate
                    log.warning("HTTP %s %s: no response from %s (%s) -> not retried, the request may have "
                                "been applied", method, name, sid, type(exc).__name__)
                    raise HTTPException(504, f"{name}: no response from {sid}; {method} is not retried "
                                             f"automatically because it may have been applied")
                log.warning("HTTP %s %s: instance %s unavailable (%s) -> trying next", method, name, sid, type(exc).__name__)
                last_error = exc
                continue
            log.info(
                "HTTP %s %s%s -> %s (%s:%s) = %d in %.0f ms",
                method, name, path, sid, addr, port, resp.status_code, (time.perf_counter() - t0) * 1000,
            )
            return resp
        raise HTTPException(503, f"{name} unavailable: {last_error}")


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
    event = make_event(routing_key, data)
    await conn.execute(
        "INSERT INTO outbox(id, routing_key, payload) VALUES($1,$2,$3::jsonb)",
        uuid.UUID(event["eventId"]), routing_key, json.dumps(event, ensure_ascii=False),
    )
    log.info("OUTBOX: stored [%s] eventId=%s (in transaction)", routing_key, event["eventId"][:8])
    return event


async def outbox_relay(db: "asyncpg.Pool", bus: "Bus") -> None:
    broker_down = False
    while True:
        sent = 0
        try:
            # 1) take a batch in a short transaction: the attempt is counted and a lease is set, so another
            #    relay instance skips these records. The counter survives a failed publish (no rollback).
            rows = await db.fetch(
                """UPDATE outbox SET attempts = attempts + 1, locked_until = now() + interval '30 seconds'
                   WHERE id IN (SELECT id FROM outbox
                                WHERE published_at IS NULL AND (locked_until IS NULL OR locked_until < now())
                                ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 100)
                   RETURNING id, routing_key, payload, created_at, attempts""")
            rows = sorted(rows, key=lambda r: r["created_at"])
            left = [r["id"] for r in rows]
            try:
                for r in rows:
                    await asyncio.wait_for(bus.publish_event(json.loads(r["payload"])), 5)
                    # 2) every confirmed record is marked at once: a failure later in the batch does not
                    #    send it again
                    await db.execute("UPDATE outbox SET published_at=now(), locked_until=NULL "
                                     "WHERE id=$1", r["id"])
                    left.remove(r["id"])
                    lag = (now() - r["created_at"]).total_seconds() * 1000
                    log.info("OUTBOX relay: [%s] %s sent, delay %.0f ms, attempt %d",
                             r["routing_key"], str(r["id"])[:8], lag, r["attempts"])
                    sent += 1
            except Exception as exc:
                # 3) give the rest back at once (no need to wait for the lease) and keep the reason
                await db.execute("UPDATE outbox SET locked_until=NULL, last_error=$2 WHERE id = ANY($1::uuid[])",
                                 left, type(exc).__name__)
                raise
            if broker_down:
                log.info("OUTBOX relay: broker is available again")
                broker_down = False
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not broker_down:
                log.warning("OUTBOX relay: broker unavailable (%s), records stay in outbox",
                            type(exc).__name__)
            broker_down = True
            await asyncio.sleep(2)
            continue
        if not sent:
            await asyncio.sleep(OUTBOX_POLL_SECONDS)


class Bus:

    def __init__(self) -> None:
        self.connection: aio_pika.abc.AbstractConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None
        self._consumers: list[tuple] = []
        self._supervisor: asyncio.Task | None = None

    async def supervise(self) -> None:
        while True:
            await asyncio.sleep(2)
            if self.connection is not None and not self.connection.is_closed \
                    and self.channel is not None and not self.channel.is_closed:
                continue
            log.warning("RabbitMQ: connection lost -> reconnecting")
            try:
                await self.connect(attempts=1)
                for args in self._consumers:
                    await self._consume(*args)
                log.info("RabbitMQ: connection restored, consumers resubscribed: %d", len(self._consumers))
            except Exception as exc:
                log.warning("RabbitMQ: broker still unavailable (%s)", type(exc).__name__)
                self.connection = None

    async def connect(self, attempts: int = 60) -> None:
        for attempt in range(attempts):
            try:
                self.connection = await aio_pika.connect(RABBIT_URL, timeout=5)
                break
            except Exception as exc:
                log.warning("RabbitMQ unavailable (%s), attempt %d", type(exc).__name__, attempt + 1)
                await asyncio.sleep(2)
        else:
            raise RuntimeError("cannot connect to RabbitMQ")
        if self._supervisor is None:
            self._supervisor = asyncio.create_task(self.supervise())
        self.channel = await self.connection.channel()
        await self.channel.set_qos(prefetch_count=10)
        self.exchange = await self.channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
        self.dlx = await self.channel.declare_exchange(DLX, aio_pika.ExchangeType.TOPIC, durable=True)
        dlq = await self.channel.declare_queue(DEAD_LETTER_QUEUE, durable=True)
        await dlq.bind(self.dlx, "#")
        log.info("RabbitMQ: connected, exchange=%s (topic)", EXCHANGE)

    async def publish(self, routing_key: str, data: dict) -> dict:
        event = make_event(routing_key, data)
        await self.publish_event(event)
        return event

    async def publish_event(self, event: dict) -> None:
        assert self.exchange is not None
        routing_key = event["type"]
        log.info("AMQP publish -> %s [%s] eventId=%s", EXCHANGE, routing_key, event["eventId"][:8])
        await self.exchange.publish(
            aio_pika.Message(
                json.dumps(event, ensure_ascii=False).encode(),
                content_type="application/json",
                delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                message_id=event["eventId"],
            ),
            routing_key=routing_key,
        )

    async def consume(self, queue_name: str, bindings: list[str], handler: Handler,
                      db: "asyncpg.Pool | None" = None, exchange: str = "events") -> None:
        self._consumers.append((queue_name, bindings, handler, db, exchange))
        await self._consume(queue_name, bindings, handler, db, exchange)

    async def _consume(self, queue_name: str, bindings: list[str], handler: Handler,
                       db: "asyncpg.Pool | None" = None, exchange: str = "events") -> None:
        assert self.channel is not None and self.exchange is not None
        if exchange == "dlx":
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
            log.info(
                "AMQP consume <- %s [%s] eventId=%s from %s",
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
                            log.info("INBOX: duplicate eventId=%s ignored", event["eventId"][:8])
                        else:
                            await handler(event, conn)
                await message.ack()
            except Exception as exc:
                log.error("Processing failed [%s] eventId=%s: %s -> nack, message goes to DLQ",
                          event.get("type"), str(event.get("eventId"))[:8], exc)
                await message.nack(requeue=False)

        await queue.consume(on_message)
        log.info("RabbitMQ: consuming queue %s, bindings=%s", queue_name, bindings)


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
            log.warning("PostgreSQL unavailable (%s), attempt %d", type(exc).__name__, attempt + 1)
            await asyncio.sleep(2)
    else:
        raise RuntimeError("cannot connect to PostgreSQL")
    async with pool.acquire() as conn, conn.transaction():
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

    @app.middleware("http")
    async def served_by(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Served-By", WHO)
        return response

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
                          coalesce(avg(extract(epoch FROM published_at - created_at)) * 1000, 0) AS avg_lag_ms,
                          coalesce(max(attempts), 0) AS max_attempts,
                          max(last_error) FILTER (WHERE published_at IS NULL) AS last_error
                   FROM outbox""")
            inbox = await svc.db.fetchval("SELECT count(*) FROM inbox")
            return {"service": SERVICE_NAME, "instance": INSTANCE, "pending": r["pending"],
                    "published": r["published"], "oldestPendingSec": round(float(r["oldest_pending_s"]), 1),
                    "avgLagMs": round(float(r["avg_lag_ms"]), 1), "maxAttempts": r["max_attempts"],
                    "lastError": r["last_error"], "inboxProcessed": inbox}

    @app.get("/chain")
    async def chain(msg: str):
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
