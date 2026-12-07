"""notification-service – контекст Notifications (generic). Сервіс-консьюмер.

Споживає reminder.break.due, reminder.break.recommended, discomfort.high_detected
і «доставляє» push-сповіщення пацієнту та email лікарю (у лабораторній – запис у БД + лог).
Ідемпотентність: унікальний event_id, повторна доставка того ж повідомлення ігнорується.
"""
import uuid

from common.svc import WHO, Service, create_app, log, to_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications (
    id          uuid PRIMARY KEY,
    event_id    uuid NOT NULL,
    channel     text NOT NULL,
    recipient   text NOT NULL,
    patient_id  uuid NOT NULL,
    text        text NOT NULL,
    delivered_by text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (event_id, channel)
);
"""

QUEUE = "notification-service.events"
BINDINGS = ["reminder.break.due", "reminder.break.recommended", "discomfort.high_detected",
            "wear.session.cancelled"]


def render(event: dict) -> list[tuple[str, str, str]]:
    d = event["data"]
    pid = d["patientId"]
    if event["type"] == "reminder.break.due":
        mins = d.get("breakDurationMin") or "?"
        return [("push", f"patient:{pid}", f"Time to take off the prosthesis and rest ({mins} min)")]
    if event["type"] == "reminder.break.recommended":
        return [("push", f"patient:{pid}", f"{d['reason']}. An unscheduled break is recommended")]
    if event["type"] == "wear.session.cancelled":
        return [("push", f"patient:{pid}", f"Could not start the wear session: {d['reason']}")]
    if event["type"] == "discomfort.high_detected":
        return [("email", f"clinician-of:{pid}",
                 f"Alert: patient reported discomfort {d['score']}/10 ({d['type']}, {d['location']})")]
    return []


async def handle(event: dict, conn) -> None:
    for channel, recipient, text in render(event):
        res = await conn.execute(
            """INSERT INTO notifications(id, event_id, channel, recipient, patient_id, text, delivered_by)
               VALUES($1,$2,$3,$4,$5,$6,$7) ON CONFLICT (event_id, channel) DO NOTHING""",
            uuid.uuid4(), uuid.UUID(event["eventId"]), channel, recipient,
            uuid.UUID(event["data"]["patientId"]), text, WHO,
        )
        if res.endswith("1"):
            log.info("[%s] -> %s: «%s»", channel.upper(), recipient[:22], text)
        else:
            log.info("Duplicate event %s ignored", event["eventId"][:8])


async def startup(s: Service):
    await s.bus.consume(QUEUE, BINDINGS, handle, db=s.db)


app, svc = create_app("notification-service", schema=SCHEMA, on_startup=startup)


@app.get("/notifications")
async def list_notifications(patientId: uuid.UUID):
    rows = await svc.db.fetch(
        "SELECT channel, recipient, text, delivered_by, created_at FROM notifications "
        "WHERE patient_id=$1 ORDER BY created_at", patientId,
    )
    return [to_json(r) for r in rows]
