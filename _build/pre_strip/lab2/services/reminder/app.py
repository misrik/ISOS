"""reminder-service – контекст Break Reminders (core). Споживач + видавець подій.

Споживає:  wear.session.started  -> планує нагадування через maxContinuousWear
           wear.session.ended    -> скасовує заплановані нагадування
           discomfort.high_detected -> рекомендує позапланову перерву
Публікує:  reminder.break.due, reminder.break.recommended, reminder.acknowledged

Планувальник зберігає нагадування в БД і забирає «дозрілі» через
SELECT ... FOR UPDATE SKIP LOCKED, тому кілька інстансів не надсилають дублікатів.
"""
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
    created_by  text NOT NULL,             -- хто опублікував вихідну подію
    handled_by  text NOT NULL              -- який інстанс reminder-service її обробив
);
CREATE INDEX IF NOT EXISTS ix_reminders_due ON reminders(due_at) WHERE status = 'Pending';
"""

QUEUE = "reminder-service.events"
BINDINGS = ["wear.session.*", "discomfort.high_detected"]


async def handle(event: dict) -> None:
    data = event["data"]
    kind = event["type"]
    if kind == "wear.session.started":
        regimen = data["regimen"]
        delay = regimen["maxContinuousWearMin"] * SECONDS_PER_MINUTE
        due = now() + timedelta(seconds=delay)
        await svc.db.execute(
            """INSERT INTO reminders(id, patient_id, session_id, kind, due_at, status, payload, created_by, handled_by)
               VALUES($1,$2,$3,'Break',$4,'Pending',$5::jsonb,$6,$7)""",
            uuid.uuid4(), uuid.UUID(data["patientId"]), uuid.UUID(data["sessionId"]), due,
            json.dumps({"breakDurationMin": regimen["breakDurationMin"]}), event["source"], WHO,
        )
        log.info("Break reminder scheduled after %d min of wear (demo: %.0f s)",
                 regimen["maxContinuousWearMin"], delay)
    elif kind == "wear.session.ended":
        res = await svc.db.execute(
            "UPDATE reminders SET status='Cancelled' WHERE session_id=$1 AND status='Pending'",
            uuid.UUID(data["sessionId"]),
        )
        log.info("Session ended, reminders cancelled: %s", res.split()[-1])
    elif kind == "discomfort.high_detected":
        rid = uuid.uuid4()
        await svc.db.execute(
            """INSERT INTO reminders(id, patient_id, session_id, kind, due_at, status, payload, created_by, handled_by)
               VALUES($1,$2,$3,'DiscomfortBreak',now(),'Sent',NULL,$4,$5)""",
            rid, uuid.UUID(data["patientId"]),
            uuid.UUID(data["wearSessionId"]) if data.get("wearSessionId") else None, event["source"], WHO,
        )
        await svc.bus.publish("reminder.break.recommended", {
            "reminderId": str(rid), "patientId": data["patientId"], "score": data["score"],
            "reason": f"High discomfort {data['score']}/10",
        })


async def scheduler_loop() -> None:
    """Періодично забирає нагадування, час яких настав, і публікує reminder.break.due."""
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
                })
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
