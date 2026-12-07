import asyncio
import json
import uuid
from datetime import timedelta

from fastapi import HTTPException

from common.svc import SECONDS_PER_MINUTE, WHO, Service, create_app, log, now, to_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id          uuid PRIMARY KEY,
    patient_id  uuid NOT NULL,
    session_id  uuid,
    kind        text NOT NULL,             -- Break | DiscomfortBreak
    due_at      timestamptz NOT NULL,
    status      text NOT NULL,             -- Pending | Sent | Acknowledged | Cancelled
    payload     jsonb,
    created_by  text NOT NULL,
    handled_by  text NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_reminders_due ON reminders(due_at) WHERE status = 'Pending';
-- sessions whose wear.session.ended was already handled: with several instances "ended" can be processed
-- before "started" of the same session, and the reminder must not be scheduled after that
CREATE TABLE IF NOT EXISTS ended_sessions (
    session_id  uuid PRIMARY KEY,
    ended_at    timestamptz NOT NULL DEFAULT now()
);
"""

QUEUE = "reminder-service.events"
BINDINGS = ["wear.session.*", "discomfort.high_detected"]
NS = uuid.UUID("6f1c2a4e-9b3d-4c8e-a1f0-2d5e7b9c0a13")


def derived_id(event: dict, what: str) -> uuid.UUID:
    """The same input event always gives the same reminder / output event id, so a redelivered event
    cannot create a second reminder or a second push (notification-service drops a known eventId)."""
    return uuid.uuid5(NS, f"{event['eventId']}:{what}")


async def lock_session(conn, session_id: uuid.UUID) -> None:
    # started/ended of one session are handled one after another even on different instances
    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1::text, 0))", str(session_id))


async def handle(event: dict) -> None:
    data = event["data"]
    kind = event["type"]
    if kind == "wear.session.started":
        regimen = data["regimen"]
        sid = uuid.UUID(data["sessionId"])
        delay = regimen["maxContinuousWearMin"] * SECONDS_PER_MINUTE
        due = now() + timedelta(seconds=delay)
        async with svc.db.acquire() as conn, conn.transaction():
            await lock_session(conn, sid)
            ended = await conn.fetchval("SELECT 1 FROM ended_sessions WHERE session_id=$1", sid)
            res = await conn.execute(
                """INSERT INTO reminders(id, patient_id, session_id, kind, due_at, status, payload, created_by, handled_by)
                   VALUES($1,$2,$3,'Break',$4,$5,$6::jsonb,$7,$8) ON CONFLICT (id) DO NOTHING""",
                derived_id(event, "break"), uuid.UUID(data["patientId"]), sid, due,
                "Cancelled" if ended else "Pending",
                json.dumps({"breakDurationMin": regimen["breakDurationMin"]}), event["source"], WHO,
            )
        if res.endswith(" 0"):
            log.info("Duplicate event %s ignored (reminder already exists)", event["eventId"][:8])
        elif ended:
            log.info("Session %s already ended (events arrived out of order) -> reminder not scheduled",
                     str(sid)[:8])
        else:
            log.info("Break reminder scheduled after %d min of wear (demo: %.0f s)",
                     regimen["maxContinuousWearMin"], delay)
    elif kind == "wear.session.ended":
        sid = uuid.UUID(data["sessionId"])
        async with svc.db.acquire() as conn, conn.transaction():
            await lock_session(conn, sid)
            await conn.execute("INSERT INTO ended_sessions(session_id) VALUES($1) ON CONFLICT DO NOTHING", sid)
            res = await conn.execute(
                "UPDATE reminders SET status='Cancelled' WHERE session_id=$1 AND status='Pending'", sid)
        log.info("Session ended, reminders cancelled: %s", res.split()[-1])
    elif kind == "discomfort.high_detected":
        rid = derived_id(event, "discomfort-break")
        res = await svc.db.execute(
            """INSERT INTO reminders(id, patient_id, session_id, kind, due_at, status, payload, created_by, handled_by)
               VALUES($1,$2,$3,'DiscomfortBreak',now(),'Sent',NULL,$4,$5) ON CONFLICT (id) DO NOTHING""",
            rid, uuid.UUID(data["patientId"]),
            uuid.UUID(data["wearSessionId"]) if data.get("wearSessionId") else None, event["source"], WHO,
        )
        if res.endswith(" 0"):
            log.info("Duplicate event %s: reminder exists, event re-published with the same id", event["eventId"][:8])
        # published again on redelivery too (the first publish may have failed) - with the same eventId,
        # so notification-service sends the push only once
        await svc.bus.publish("reminder.break.recommended", {
            "reminderId": str(rid), "patientId": data["patientId"], "score": data["score"],
            "reason": f"High discomfort {data['score']}/10",
        }, event_id=derived_id(event, "recommended"))


async def scheduler_loop() -> None:
    while True:
        try:
            rows = await svc.db.fetch(
                """UPDATE reminders SET status='Sent'
                   WHERE id IN (SELECT id FROM reminders
                                WHERE status='Pending' AND due_at <= now()
                                ORDER BY due_at FOR UPDATE SKIP LOCKED LIMIT 50)
                   RETURNING id, patient_id, session_id, payload"""
            )
            for r in rows:
                log.info("Break is due for session %s", str(r["session_id"])[:8])
                payload = json.loads(r["payload"]) if r["payload"] else {}
                await svc.bus.publish("reminder.break.due", {
                    "reminderId": str(r["id"]), "patientId": str(r["patient_id"]),
                    "sessionId": str(r["session_id"]),
                    "breakDurationMin": payload.get("breakDurationMin"),
                }, event_id=uuid.uuid5(NS, f"{r['id']}:due"))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("scheduler error")
        await asyncio.sleep(1)


async def startup(s: Service):
    await s.bus.consume(QUEUE, BINDINGS, handle)
    return asyncio.create_task(scheduler_loop())


app, svc = create_app("reminder-service", schema=SCHEMA, on_startup=startup)


@app.get("/reminders")
async def list_reminders(patientId: uuid.UUID):
    rows = await svc.db.fetch(
        "SELECT * FROM reminders WHERE patient_id=$1 ORDER BY due_at", patientId
    )
    return [to_json(r) for r in rows]


@app.post("/reminders/{reminder_id}/ack")
async def acknowledge(reminder_id: uuid.UUID):
    row = await svc.db.fetchrow(
        "UPDATE reminders SET status='Acknowledged' WHERE id=$1 AND status='Sent' RETURNING *",
        reminder_id,
    )
    if not row:
        raise HTTPException(404, "Reminder not found or already acknowledged")
    await svc.bus.publish("reminder.acknowledged", {
        "reminderId": str(reminder_id), "patientId": str(row["patient_id"]),
    })
    return to_json(row)
