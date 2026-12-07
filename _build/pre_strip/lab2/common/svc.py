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
DLX = "prosthesis.dlx"
DEAD_LETTER_QUEUE = "prosthesis.dead-letter"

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
                "DeregisterCriticalServiceAfter": "30s",
            },
        }
        for attempt in range(60):
            try:
                r = await self.http.put(f"{CONSUL_URL}/v1/agent/service/register", json=payload)
                r.raise_for_status()
                log.info("Consul: registered %s at %s:%s", self.service_id, self.ip, PORT)
                return
            except Exception as exc:  # consul ще не готовий
                log.warning("Consul unavailable (%s), attempt %d", type(exc).__name__, attempt + 1)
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
        """Синхронний виклик іншого сервісу: discovery -> вибір інстансу round-robin -> HTTP.
        Якщо інстанс не відповідає, запит повторюється на наступному (простий failover)."""
        found = await self.instances(name)
        if not found:
            raise HTTPException(503, f"No healthy instances of {name}")
        counter = self._rr.setdefault(name, itertools.count())
        start = next(counter)
        last_error: Exception | None = None
        for i in range(min(len(found), 3)):
            sid, addr, port = found[(start + i) % len(found)]
            t0 = time.perf_counter()
            try:
                resp = await self.http.request(method, f"http://{addr}:{port}{path}", **kwargs)
            except httpx.TransportError as exc:
                log.warning("HTTP %s %s: instance %s unavailable (%s) -> trying next", method, name, sid, type(exc).__name__)
                self._cache.pop(name, None)
                last_error = exc
                continue
            log.info(
                "HTTP %s %s%s -> %s (%s:%s) = %d in %.0f ms",
                method, name, path, sid, addr, port, resp.status_code, (time.perf_counter() - t0) * 1000,
            )
            return resp
        raise HTTPException(503, f"{name} unavailable: {last_error}")


# --------------------------------------------------------------------------- messaging
Handler = Callable[[dict], Awaitable[None]]


class Bus:
    """Асинхронна комунікація через RabbitMQ: topic exchange + durable черги + dead-letter."""

    def __init__(self) -> None:
        self.connection: aio_pika.abc.AbstractRobustConnection | None = None
        self.channel: aio_pika.abc.AbstractChannel | None = None
        self.exchange: aio_pika.abc.AbstractExchange | None = None

    async def connect(self) -> None:
        for attempt in range(60):
            try:
                self.connection = await aio_pika.connect_robust(RABBIT_URL)
                break
            except Exception as exc:
                log.warning("RabbitMQ unavailable (%s), attempt %d", type(exc).__name__, attempt + 1)
                await asyncio.sleep(2)
        else:
            raise RuntimeError("cannot connect to RabbitMQ")
        self.channel = await self.connection.channel()
        await self.channel.set_qos(prefetch_count=10)
        self.exchange = await self.channel.declare_exchange(EXCHANGE, aio_pika.ExchangeType.TOPIC, durable=True)
        dlx = await self.channel.declare_exchange(DLX, aio_pika.ExchangeType.FANOUT, durable=True)
        dlq = await self.channel.declare_queue(DEAD_LETTER_QUEUE, durable=True)
        await dlq.bind(dlx)
        log.info("RabbitMQ: connected, exchange=%s (topic)", EXCHANGE)

    async def publish(self, routing_key: str, data: dict) -> dict:
        assert self.exchange is not None
        event = {
            "eventId": str(uuid.uuid4()),
            "type": routing_key,
            "occurredAt": now().isoformat(),
            "source": WHO,
            "data": to_json(data),
        }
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
        return event

    async def consume(self, queue_name: str, bindings: list[str], handler: Handler) -> None:
        assert self.channel is not None and self.exchange is not None
        queue = await self.channel.declare_queue(
            queue_name, durable=True, arguments={"x-dead-letter-exchange": DLX}
        )
        for key in bindings:
            await queue.bind(self.exchange, key)

        async def on_message(message: aio_pika.abc.AbstractIncomingMessage) -> None:
            event = json.loads(message.body)
            log.info(
                "AMQP consume <- %s [%s] eventId=%s from %s",
                queue_name, event.get("type"), str(event.get("eventId"))[:8], event.get("source"),
            )
            try:
                await handler(event)
                await message.ack()
            except Exception:
                log.exception("Event handling failed, message -> dead-letter")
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
    if schema:
        async with pool.acquire() as conn, conn.transaction():
            # advisory lock: кілька інстансів одночасно не створюватимуть схему
            await conn.execute("SELECT pg_advisory_xact_lock(4242)")
            await conn.execute(schema)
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
        if svc.bus.connection:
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
