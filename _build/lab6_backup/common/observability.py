"""ЛР6: спостережуваність – структуровані логи, метрики Prometheus, розподілене трасування (OpenTelemetry).

  * Логи    – JSON в stdout: ts, level, service, instance, logger, msg, trace_id, span_id
              (збирає Promtail -> Loki; trace_id веде в Jaeger)
  * Метрики – /metrics: latency histogram (p50/p95/p99), throughput, помилки, outbox lag, бізнес-метрики
  * Трасування – OTLP/HTTP -> Jaeger; W3C traceparent передається через HTTP, outbox і заголовки AMQP
  * Chaos   – POST /chaos {delay_ms, error_rate} для перевірки алертів і авто-відкату
"""
from __future__ import annotations

import json
import logging
import os
import random
import sys
import time

from opentelemetry import context as otel_context
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Gauge, Histogram

OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://jaeger:4318")
TRACING = os.getenv("OTEL_TRACING", "true") == "true"


# ------------------------------------------------------------------ логи
class JsonFormatter(logging.Formatter):
    def __init__(self, service: str, instance: str):
        super().__init__()
        self.service, self.instance = service, instance

    def format(self, record: logging.LogRecord) -> str:
        ctx = trace.get_current_span().get_span_context()
        doc = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created)) + f".{int(record.msecs):03d}",
            "level": record.levelname, "service": self.service, "instance": self.instance,
            "logger": record.name, "msg": record.getMessage(),
        }
        if ctx.is_valid:
            doc["trace_id"] = format(ctx.trace_id, "032x")
            doc["span_id"] = format(ctx.span_id, "016x")
        for k in ("event_type", "event_id", "http_status", "route", "duration_ms"):
            if hasattr(record, k):
                doc[k] = getattr(record, k)
        if record.exc_info:
            doc["exc"] = self.formatException(record.exc_info)
        return json.dumps(doc, ensure_ascii=False)


def setup_logging(service: str, instance: str) -> None:
    h = logging.StreamHandler(sys.stdout)
    h.setFormatter(JsonFormatter(service, instance))
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "aio_pika", "aiormq", "uvicorn.access", "opentelemetry"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# ------------------------------------------------------------------ трасування
def setup_tracing(service: str, instance: str) -> None:
    if not TRACING:
        return
    provider = TracerProvider(resource=Resource.create({
        "service.name": service, "service.instance.id": instance, "deployment.environment": "lab6"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{OTLP_ENDPOINT}/v1/traces")))
    trace.set_tracer_provider(provider)
    from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    HTTPXClientInstrumentor().instrument()
    AsyncPGInstrumentor().instrument()


def instrument_app(app) -> None:
    if TRACING:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        FastAPIInstrumentor.instrument_app(app, excluded_urls="health,metrics")


tracer = trace.get_tracer("prosthesis")


def inject_context() -> dict:
    """Поточний trace context -> dict (traceparent) для outbox / заголовків AMQP."""
    carrier: dict = {}
    propagate.inject(carrier)
    return carrier


def extract_context(carrier: dict | None):
    return propagate.extract(carrier or {})


def current_trace_id() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


attach, detach = otel_context.attach, otel_context.detach

# ------------------------------------------------------------------ метрики
BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
HTTP_LATENCY = Histogram("http_server_request_duration_seconds", "Тривалість обробки HTTP-запиту",
                         ["method", "route", "status"], buckets=BUCKETS)
HTTP_REQUESTS = Counter("http_server_requests", "Кількість HTTP-запитів", ["method", "route", "status"])
UPSTREAM_LATENCY = Histogram("http_client_request_duration_seconds", "Синхронні виклики інших сервісів",
                             ["target", "status"], buckets=BUCKETS)
OUTBOX_PENDING = Gauge("outbox_pending_events", "Невідправлені події в outbox")
OUTBOX_OLDEST = Gauge("outbox_oldest_pending_seconds", "Вік найстаршої невідправленої події (replication lag)")
OUTBOX_LAG = Histogram("outbox_publish_lag_seconds", "Затримка від запису в outbox до підтвердження брокером",
                       buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60))
EVENTS_CONSUMED = Counter("events_consumed", "Спожиті повідомлення", ["queue", "type", "result"])
BUSINESS = Counter("business_events", "Бізнес-події домену", ["event"])

# ------------------------------------------------------------------ chaos
CHAOS = {"delay_ms": 0, "error_rate": 0.0}


async def chaos_effect() -> bool:
    """Повертає True, якщо запит треба завершити помилкою 500."""
    import asyncio
    if CHAOS["delay_ms"]:
        await asyncio.sleep(CHAOS["delay_ms"] / 1000 * random.uniform(0.8, 1.2))
    return random.random() < CHAOS["error_rate"]
