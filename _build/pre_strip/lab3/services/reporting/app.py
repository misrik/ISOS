"""reporting-service – контекст Reporting & Analytics (supporting). Сервіс-консьюмер.

Підписаний на всі доменні події (binding key "#"), будує read-модель (CQRS)
для денного звіту лікаря. Ідемпотентний запис за eventId.
"""
import json
import uuid

from common.svc import WHO, Service, create_app, to_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id    uuid PRIMARY KEY,
    type        text NOT NULL,
    patient_id  uuid,
    occurred_at timestamptz NOT NULL,
    source      text NOT NULL,
    data        jsonb NOT NULL,
    consumed_by text NOT NULL,
    consumed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_events_patient ON events(patient_id, occurred_at);
"""

QUEUE = "reporting-service.events"
BINDINGS = ["#"]


async def handle(event: dict, conn) -> None:
    pid = event["data"].get("patientId")
    await conn.execute(
        """INSERT INTO events(event_id, type, patient_id, occurred_at, source, data, consumed_by)
           VALUES($1,$2,$3,$4::text::timestamptz,$5,$6::jsonb,$7) ON CONFLICT (event_id) DO NOTHING""",
        uuid.UUID(event["eventId"]), event["type"], uuid.UUID(pid) if pid else None,
        event["occurredAt"], event["source"], json.dumps(event["data"], ensure_ascii=False), WHO,
    )


async def startup(s: Service):
    await s.bus.consume(QUEUE, BINDINGS, handle, db=s.db)


app, svc = create_app("reporting-service", schema=SCHEMA, on_startup=startup)


@app.get("/reports/daily")
async def daily_report(patientId: uuid.UUID):
    rows = await svc.db.fetch(
        "SELECT type, data, source, consumed_by, occurred_at FROM events "
        "WHERE patient_id=$1 ORDER BY occurred_at", patientId,
    )
    events = [(r["type"], json.loads(r["data"])) for r in rows]
    scores = [d["score"] for t, d in events if t == "discomfort.reported"]
    wear = sum(d.get("durationMin", 0) for t, d in events if t == "wear.session.ended")
    target = next((d["dailyTargetMin"] for t, d in reversed(events) if t == "profile.regimen.prescribed"), None)
    by_type: dict[str, int] = {}
    for t, _ in events:
        by_type[t] = by_type.get(t, 0) + 1
    return {
        "patientId": str(patientId),
        "sessionsStarted": by_type.get("wear.session.activated", 0),
        "sessionsCancelled": by_type.get("wear.session.cancelled", 0),
        "sessionsCompleted": by_type.get("wear.session.ended", 0),
        "totalWearMin": round(wear, 1),
        "dailyTargetMin": target,
        "targetReachedPct": round(100 * wear / target, 1) if target else None,
        "breakRemindersSent": by_type.get("reminder.break.due", 0),
        "remindersAcknowledged": by_type.get("reminder.acknowledged", 0),
        "discomfort": {"count": len(scores), "avg": round(sum(scores) / len(scores), 1) if scores else None,
                       "max": max(scores) if scores else None},
        "highDiscomfortAlerts": by_type.get("discomfort.high_detected", 0),
        "eventsByType": by_type,
        "timeline": [
            {"at": to_json(r["occurred_at"]), "type": r["type"], "source": r["source"],
             "consumedBy": r["consumed_by"]} for r in rows
        ],
    }
