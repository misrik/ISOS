"""reminder-service – контекст Break Reminders (core). Учасник SAGA «Старт сесії носіння».

Споживає (з Transactional Inbox):
  wear.session.started   -> T2: перевіряє правило перерв і планує нагадування,
                            відповідає подією reminder.scheduled (через outbox);
                            якщо правило некоректне – кидає помилку -> nack -> DLQ -> компенсація
  wear.session.ended / wear.session.cancelled -> скасовує заплановані нагадування
  discomfort.high_detected -> рекомендує позапланову перерву
Публікує (через outbox): reminder.scheduled, reminder.break.due, reminder.break.recommended,
                          reminder.acknowledged
"""
import asyncio
import json
import os
import uuid
from datetime import timedelta

from fastapi import HTTPException

from common.svc import SECONDS_PER_MINUTE, WHO, Service, create_app, log, now, outbox_add, to_json

# Fault injection для демонстрації (за замовчуванням вимкнено)
FAIL_ALL = os.getenv("REMINDER_FAIL_ALL", "false").lower() == "true"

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
"""

QUEUE = "reminder-service.events"
BINDINGS = ["wear.session.*", "discomfort.high_detected"]


class BreakRuleViolation(Exception):
    """Порушення інваріанта Value Object BreakRule (ЛР1)."""


def validate_break_rule(regimen: dict) -> None:
    if FAIL_ALL:
        raise BreakRuleViolation("fault injection: REMINDER_FAIL_ALL=true")
    if regimen["breakDurationMin"] >= regimen["maxContinuousWearMin"]:
        raise BreakRuleViolation(
            f"перерва {regimen['breakDurationMin']} хв не може бути довшою за безперервне носіння "
            f"{regimen['maxContinuousWearMin']} хв")


async def handle(event: dict, conn) -> None:
    data = event["data"]
    kind = event["type"]
    if kind == "wear.session.started":
        regimen = data["regimen"]
        validate_break_rule(regimen)                         # може кинути помилку -> DLQ
        delay = regimen["maxContinuousWearMin"] * SECONDS_PER_MINUTE
        due = now() + timedelta(seconds=delay)
        rid = uuid.uuid4()
        await conn.execute(
            """INSERT INTO reminders(id, patient_id, session_id, kind, due_at, status, payload, created_by, handled_by)
               VALUES($1,$2,$3,'Break',$4,'Pending',$5::jsonb,$6,$7)""",
            rid, uuid.UUID(data["patientId"]), uuid.UUID(data["sessionId"]), due,
            json.dumps({"breakDurationMin": regimen["breakDurationMin"]}), event["source"], WHO)
        await outbox_add(conn, "reminder.scheduled", {          # відповідь учасника саги
            "sagaId": data["sagaId"], "sessionId": data["sessionId"], "patientId": data["patientId"],
            "reminderId": str(rid), "dueAt": due})
        log.info("Заплановано нагадування про перерву через %d хв носіння (демо: %.0f с)",
                 regimen["maxContinuousWearMin"], delay)
    elif kind in ("wear.session.ended", "wear.session.cancelled"):
        res = await conn.execute(
            "UPDATE reminders SET status='Cancelled' WHERE session_id=$1 AND status='Pending'",
            uuid.UUID(data["sessionId"]))
        log.info("Сесію %s, скасовано нагадувань: %s",
                 "завершено" if kind.endswith("ended") else "скасовано", res.split()[-1])
    elif kind == "discomfort.high_detected":
        rid = uuid.uuid4()
        await conn.execute(
            """INSERT INTO reminders(id, patient_id, session_id, kind, due_at, status, payload, created_by, handled_by)
               VALUES($1,$2,$3,'DiscomfortBreak',now(),'Sent',NULL,$4,$5)""",
            rid, uuid.UUID(data["patientId"]),
            uuid.UUID(data["wearSessionId"]) if data.get("wearSessionId") else None, event["source"], WHO)
        await outbox_add(conn, "reminder.break.recommended", {
            "reminderId": str(rid), "patientId": data["patientId"], "score": data["score"],
            "reason": f"Високий дискомфорт {data['score']}/10"})


async def scheduler_loop() -> None:
    """Забирає нагадування, час яких настав; статус і подія змінюються в одній транзакції."""
    while True:
        try:
            async with svc.db.acquire() as conn, conn.transaction():
                rows = await conn.fetch(
                    """UPDATE reminders SET status='Sent'
                       WHERE id IN (SELECT id FROM reminders
                                    WHERE status='Pending' AND due_at <= now()
                                    ORDER BY due_at FOR UPDATE SKIP LOCKED LIMIT 50)
                       RETURNING id, patient_id, session_id, payload""")
                for r in rows:
                    payload = json.loads(r["payload"]) if r["payload"] else {}
                    log.info("Час перерви настав для сесії %s", str(r["session_id"])[:8])
                    await outbox_add(conn, "reminder.break.due", {
                        "reminderId": str(r["id"]), "patientId": str(r["patient_id"]),
                        "sessionId": str(r["session_id"]), "breakDurationMin": payload.get("breakDurationMin")})
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("scheduler error")
        await asyncio.sleep(1)


async def startup(s: Service):
    await s.bus.consume(QUEUE, BINDINGS, handle, db=s.db)
    return asyncio.create_task(scheduler_loop())


app, svc = create_app("reminder-service", schema=SCHEMA, on_startup=startup)


@app.get("/reminders")
async def list_reminders(patientId: uuid.UUID):
    rows = await svc.db.fetch("SELECT * FROM reminders WHERE patient_id=$1 ORDER BY due_at", patientId)
    return [to_json(r) for r in rows]


@app.post("/reminders/{reminder_id}/ack")
async def acknowledge(reminder_id: uuid.UUID):
    async with svc.db.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            "UPDATE reminders SET status='Acknowledged' WHERE id=$1 AND status='Sent' RETURNING *", reminder_id)
        if not row:
            raise HTTPException(404, "Нагадування не знайдено або вже підтверджено")
        await outbox_add(conn, "reminder.acknowledged", {
            "reminderId": str(reminder_id), "patientId": str(row["patient_id"])})
    return to_json(row)
