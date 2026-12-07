"""wear-tracking-service – контекст Wear Tracking (core). Продюсер і власник SAGA «Старт сесії носіння».

SAGA StartWearSession (локальні транзакції + компенсація):
  T1  wear-tracking:  сесія Pending + saga STARTED + outbox[wear.session.started]   (одна транзакція)
  T2  reminder:       планує нагадування + outbox[reminder.scheduled]               (інший сервіс, своя БД)
  T3  wear-tracking:  reminder.scheduled -> сесія Active, saga COMPLETED + outbox[wear.session.activated]
  C1  компенсація:    повідомлення T2 потрапило в DLQ або минув таймаут ->
                      сесія Cancelled, saga COMPENSATED + outbox[wear.session.cancelled]
Журнал SAGA (saga_log) зберігає кожен крок як подію.
"""
import asyncio
import json
import os
import uuid
from datetime import date, timedelta

import asyncpg
from fastapi import HTTPException
from pydantic import BaseModel

from common import observability as obs
from common.svc import (SECONDS_PER_MINUTE, WHO, Service, create_app, log, now, outbox_add,
                        to_json)

SAGA_TIMEOUT = float(os.getenv("SAGA_TIMEOUT_SECONDS", "8"))
SAGA_PARTICIPANTS = {"reminder-service.events"}  # черги, помилка яких відкочує сагу

SCHEMA = """
CREATE TABLE IF NOT EXISTS wear_sessions (
    id            uuid PRIMARY KEY,
    patient_id    uuid NOT NULL,
    prosthesis    text NOT NULL,
    started_at    timestamptz NOT NULL,
    ended_at      timestamptz,
    status        text NOT NULL,            -- Pending | Active | Completed | Cancelled
    regimen       jsonb NOT NULL,
    source        text NOT NULL,
    cancel_reason text,
    version       int NOT NULL DEFAULT 0     -- optimistic locking
);
-- інваріант агрегату WearDay: не більше однієї незавершеної сесії на пацієнта
CREATE UNIQUE INDEX IF NOT EXISTS ux_one_open_session
    ON wear_sessions(patient_id) WHERE status IN ('Pending', 'Active');
CREATE TABLE IF NOT EXISTS sagas (
    id          uuid PRIMARY KEY,
    type        text NOT NULL,
    session_id  uuid NOT NULL REFERENCES wear_sessions(id),
    state       text NOT NULL,              -- STARTED | COMPLETED | COMPENSATED
    deadline    timestamptz NOT NULL,
    reason      text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_sagas_started ON sagas(deadline) WHERE state = 'STARTED';
CREATE TABLE IF NOT EXISTS saga_log (
    id       bigserial PRIMARY KEY,
    saga_id  uuid NOT NULL,
    at       timestamptz NOT NULL DEFAULT clock_timestamp(),
    step     text NOT NULL,
    details  jsonb
);
"""


class StartSessionIn(BaseModel):
    patientId: uuid.UUID
    prosthesisId: str = "default"
    source: str = "MobileApp"


def _session(r) -> dict:
    d = to_json(r)
    return {
        "id": d["id"], "patientId": d["patient_id"], "prosthesisId": d["prosthesis"],
        "startedAt": d["started_at"], "endedAt": d["ended_at"], "status": d["status"],
        "cancelReason": d["cancel_reason"], "version": d["version"], "source": d["source"],
        "regimen": json.loads(r["regimen"]),
    }


async def saga_log(conn, saga_id, step: str, **details) -> None:
    await conn.execute("INSERT INTO saga_log(saga_id, step, details) VALUES($1,$2,$3::jsonb)",
                       saga_id, step, json.dumps(to_json(details), ensure_ascii=False))
    log.info("SAGA %s: %s %s", str(saga_id)[:8], step, json.dumps(to_json(details), ensure_ascii=False))


async def compensate(conn, saga_id: uuid.UUID, reason: str) -> bool:
    """Компенсуюча транзакція C1 (ідемпотентна: виконується лише для саги в стані STARTED)."""
    saga = await conn.fetchrow("SELECT * FROM sagas WHERE id=$1 FOR UPDATE", saga_id)
    if saga is None or saga["state"] != "STARTED":
        log.info("SAGA %s: no compensation needed (state %s)", str(saga_id)[:8],
                 saga["state"] if saga else "—")
        return False
    await saga_log(conn, saga_id, "COMPENSATING", reason=reason)
    row = await conn.fetchrow(
        """UPDATE wear_sessions SET status='Cancelled', cancel_reason=$2, ended_at=now(),
                  version=version+1
           WHERE id=$1 AND status='Pending' RETURNING *""", saga["session_id"], reason)
    await conn.execute("UPDATE sagas SET state='COMPENSATED', reason=$2, updated_at=now() WHERE id=$1",
                       saga_id, reason)
    if row:
        await outbox_add(conn, "wear.session.cancelled", {
            "sessionId": str(row["id"]), "patientId": str(row["patient_id"]),
            "sagaId": str(saga_id), "reason": reason})
    await saga_log(conn, saga_id, "COMPENSATED", sessionStatus="Cancelled")
    obs.BUSINESS.labels("saga_compensated").inc()
    return True


# ------------------------------------------------------------------ обробники подій
async def on_reply(event: dict, conn) -> None:
    """T3: учасник саги успішно виконав свій крок."""
    data = event["data"]
    saga_id = uuid.UUID(data["sagaId"])
    saga = await conn.fetchrow("SELECT * FROM sagas WHERE id=$1 FOR UPDATE", saga_id)
    if saga is None:
        return
    if saga["state"] != "STARTED":
        # відповідь прийшла після таймауту: сесію вже скасовано, подія wear.session.cancelled
        # змусить reminder-service прибрати своє нагадування
        await saga_log(conn, saga_id, "LATE_REPLY_IGNORED", reply="reminder.scheduled", sagaState=saga["state"])
        return
    s = await conn.fetchrow("SELECT version FROM wear_sessions WHERE id=$1", saga["session_id"])
    row = await conn.fetchrow(
        """UPDATE wear_sessions SET status='Active', version=version+1
           WHERE id=$1 AND status='Pending' AND version=$2 RETURNING *""",   # optimistic lock
        saga["session_id"], s["version"])
    if row is None:
        raise RuntimeError("session version conflict (optimistic lock)")
    await saga_log(conn, saga_id, "STEP_OK", participant=event["source"], reminderId=data["reminderId"])
    await conn.execute("UPDATE sagas SET state='COMPLETED', updated_at=now() WHERE id=$1", saga_id)
    await outbox_add(conn, "wear.session.activated", {
        "sessionId": str(row["id"]), "patientId": str(row["patient_id"]), "sagaId": str(saga_id)})
    await saga_log(conn, saga_id, "COMPLETED", sessionStatus="Active")
    obs.BUSINESS.labels("saga_completed").inc()


async def on_dead_letter(event: dict, conn) -> None:
    """C1 за повідомленням з DLQ: учасник саги не зміг обробити wear.session.started."""
    deaths = event["_meta"].get("x-death") or []
    queues = {d.get("queue") for d in deaths}
    if not queues & SAGA_PARTICIPANTS:
        log.info("DLQ: [%s] from %s is not part of a saga, skipped", event["type"], queues)
        return
    data = event["data"]
    reason = f"DLQ: {', '.join(sorted(queues))} rejected {event['type']}"
    await saga_log(conn, uuid.UUID(data["sagaId"]), "STEP_FAILED",
                   queue=sorted(queues), reason=deaths[0].get("reason") if deaths else None)
    await compensate(conn, uuid.UUID(data["sagaId"]), reason)


async def saga_watchdog() -> None:
    """C1 за таймаутом: якщо учасник не відповів до deadline – відкат."""
    while True:
        try:
            async with svc.db.acquire() as conn, conn.transaction():
                rows = await conn.fetch(
                    """SELECT id FROM sagas WHERE state='STARTED' AND deadline < now()
                       FOR UPDATE SKIP LOCKED LIMIT 20""")
                for r in rows:
                    await saga_log(conn, r["id"], "TIMEOUT", timeoutSec=SAGA_TIMEOUT)
                    await compensate(conn, r["id"], f"TIMEOUT: no reply within {SAGA_TIMEOUT:.0f} s")
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("saga watchdog error")
        await asyncio.sleep(1)


async def startup(s: Service):
    await s.bus.consume("wear-tracking-service.events", ["reminder.scheduled"], on_reply, db=s.db)
    await s.bus.consume("wear-tracking-service.dlq", ["wear.session.started"], on_dead_letter,
                        db=s.db, exchange="dlx")
    return asyncio.create_task(saga_watchdog())


app, svc = create_app("wear-tracking-service", schema=SCHEMA, on_startup=startup)


# ------------------------------------------------------------------ API
@app.post("/wear-sessions", status_code=202)
async def start_session(body: StartSessionIn):
    # синхронний виклик patient-profile-service (як у ЛР2)
    resp = await svc.discovery.call("patient-profile-service", "GET", f"/patients/{body.patientId}/regimen")
    if resp.status_code == 404:
        raise HTTPException(422, "Patient has no prescribed wear regimen")
    resp.raise_for_status()
    regimen = resp.json()
    sid, saga_id = uuid.uuid4(), uuid.uuid4()
    try:
        async with svc.db.acquire() as conn, conn.transaction():   # T1 – одна локальна транзакція
            row = await conn.fetchrow(
                """INSERT INTO wear_sessions(id, patient_id, prosthesis, started_at, status, regimen, source)
                   VALUES($1,$2,$3,$4,'Pending',$5::jsonb,$6) RETURNING *""",
                sid, body.patientId, body.prosthesisId, now(), json.dumps(regimen), body.source)
            await conn.execute(
                "INSERT INTO sagas(id, type, session_id, state, deadline) VALUES($1,'StartWearSession',$2,'STARTED',$3)",
                saga_id, sid, now() + timedelta(seconds=SAGA_TIMEOUT))
            await saga_log(conn, saga_id, "STARTED", sessionId=sid, deadlineSec=SAGA_TIMEOUT)
            await outbox_add(conn, "wear.session.started", {
                "sessionId": str(sid), "sagaId": str(saga_id), "patientId": str(body.patientId),
                "startedAt": row["started_at"], "regimen": regimen})
    except asyncpg.UniqueViolationError:
        raise HTTPException(409, "Patient already has an unfinished wear session")
    session = _session(row)
    session["sagaId"] = str(saga_id)
    session["regimenServedBy"] = resp.headers.get("x-served-by")
    return session


@app.get("/wear-sessions/active")
async def active_session(patientId: uuid.UUID):
    row = await svc.db.fetchrow(
        "SELECT * FROM wear_sessions WHERE patient_id=$1 AND status IN ('Pending','Active')", patientId)
    if not row:
        raise HTTPException(404, "No active session")
    return _session(row)


@app.get("/wear-sessions/{session_id}")
async def get_session(session_id: uuid.UUID):
    row = await svc.db.fetchrow("SELECT * FROM wear_sessions WHERE id=$1", session_id)
    if not row:
        raise HTTPException(404, "Session not found")
    saga = await svc.db.fetchrow("SELECT * FROM sagas WHERE session_id=$1", session_id)
    steps = await svc.db.fetch("SELECT at, step, details FROM saga_log WHERE saga_id=$1 ORDER BY id",
                               saga["id"]) if saga else []
    out = _session(row)
    out["saga"] = {"id": str(saga["id"]), "state": saga["state"], "reason": saga["reason"],
                   "log": [{"at": to_json(x["at"]), "step": x["step"], "details": json.loads(x["details"])}
                           for x in steps]} if saga else None
    return out


@app.post("/wear-sessions/{session_id}/stop")
async def stop_session(session_id: uuid.UUID):
    async with svc.db.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            """UPDATE wear_sessions SET status='Completed', ended_at=now(), version=version+1
               WHERE id=$1 AND status='Active' RETURNING *""", session_id)
        if not row:
            raise HTTPException(409, "Session is not active (Pending/Cancelled/Completed)")
        elapsed = (row["ended_at"] - row["started_at"]).total_seconds()
        duration_min = round(elapsed / SECONDS_PER_MINUTE, 1)
        await outbox_add(conn, "wear.session.ended", {
            "sessionId": str(row["id"]), "patientId": str(row["patient_id"]), "durationMin": duration_min})
    session = _session(row)
    session["durationMin"] = duration_min
    return session


@app.get("/wear-days/{day}")
async def wear_day(day: date, patientId: uuid.UUID):
    rows = await svc.db.fetch(
        """SELECT * FROM wear_sessions
           WHERE patient_id=$1 AND (started_at AT TIME ZONE 'Europe/Kyiv')::date = $2
           ORDER BY started_at""", patientId, day)
    total = sum(((r["ended_at"] - r["started_at"]).total_seconds() / SECONDS_PER_MINUTE)
                for r in rows if r["ended_at"] and r["status"] == "Completed")
    return {"patientId": str(patientId), "day": day.isoformat(), "sessions": [_session(r) for r in rows],
            "totalWearMin": round(total, 1)}


@app.get("/sagas")
async def list_sagas(limit: int = 20):
    rows = await svc.db.fetch(
        """SELECT s.id, s.state, s.reason, s.created_at, s.updated_at, w.status AS session_status
           FROM sagas s JOIN wear_sessions w ON w.id = s.session_id ORDER BY s.created_at DESC LIMIT $1""", limit)
    return [to_json(r) for r in rows]
