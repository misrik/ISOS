"""discomfort-service – контекст Discomfort Monitoring (core).

Фіксує оцінки дискомфорту 1–10. СИНХРОННО запитує у wear-tracking-service
активну сесію (Shared ID: зберігається лише wearSessionId).
Публікує: discomfort.reported, discomfort.high_detected
"""
import os
import uuid
from enum import Enum

from fastapi import HTTPException
from pydantic import BaseModel, Field

from common import observability as obs
from common.svc import create_app, outbox_add, to_json

HIGH_THRESHOLD = int(os.getenv("HIGH_DISCOMFORT_THRESHOLD", "7"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS discomfort_entries (
    id              uuid PRIMARY KEY,
    patient_id      uuid NOT NULL,
    wear_session_id uuid,
    score           int  NOT NULL CHECK (score BETWEEN 1 AND 10),
    location        text NOT NULL,
    type            text NOT NULL,
    note            text,
    recorded_at     timestamptz NOT NULL DEFAULT now()
);
"""

app, svc = create_app("discomfort-service", schema=SCHEMA)


class BodyLocation(str, Enum):
    distal = "distal"
    lateral = "lateral"
    medial = "medial"
    anterior = "anterior"
    posterior = "posterior"


class DiscomfortType(str, Enum):
    chafing = "chafing"
    pain = "pain"
    pressure = "pressure"
    swelling = "swelling"
    itching = "itching"
    phantom = "phantom"


class DiscomfortIn(BaseModel):
    patientId: uuid.UUID
    score: int = Field(ge=1, le=10)  # Value Object DiscomfortScore
    location: BodyLocation = BodyLocation.distal
    type: DiscomfortType = DiscomfortType.pain
    note: str | None = None


def severity(score: int) -> str:
    return "mild" if score <= 3 else "moderate" if score <= 6 else "severe"


@app.post("/discomfort", status_code=201)
async def report_discomfort(body: DiscomfortIn):
    # синхронний запит до wear-tracking-service: чи є активна сесія носіння
    resp = await svc.discovery.call("wear-tracking-service", "GET", "/wear-sessions/active",
                                    params={"patientId": str(body.patientId)})
    session_id = resp.json()["id"] if resp.status_code == 200 else None

    entry_id = uuid.uuid4()
    async with svc.db.acquire() as conn, conn.transaction():
        entry = await _save(conn, entry_id, body, session_id)
    entry["activeSessionServedBy"] = resp.headers.get("x-served-by")
    return entry


async def _save(conn, entry_id, body, session_id):
    row = await conn.fetchrow(
        """INSERT INTO discomfort_entries(id, patient_id, wear_session_id, score, location, type, note)
           VALUES($1,$2,$3,$4,$5,$6,$7) RETURNING *""",
        entry_id, body.patientId, uuid.UUID(session_id) if session_id else None,
        body.score, body.location.value, body.type.value, body.note,
    )
    entry = {"id": str(entry_id), "patientId": str(body.patientId), "wearSessionId": session_id,
             "score": body.score, "severity": severity(body.score), "location": body.location.value,
             "type": body.type.value, "note": body.note, "recordedAt": to_json(row["recorded_at"])}

    await outbox_add(conn, "discomfort.reported", entry)
    obs.BUSINESS.labels(f"discomfort_{entry['severity']}").inc()
    entry["alert"] = body.score >= HIGH_THRESHOLD
    if body.score >= HIGH_THRESHOLD:
        await outbox_add(conn, "discomfort.high_detected", {**entry, "threshold": HIGH_THRESHOLD})
    return entry


@app.get("/discomfort")
async def list_discomfort(patientId: uuid.UUID):
    rows = await svc.db.fetch(
        "SELECT * FROM discomfort_entries WHERE patient_id=$1 ORDER BY recorded_at", patientId
    )
    if rows is None:
        raise HTTPException(404)
    return [to_json(r) for r in rows]
