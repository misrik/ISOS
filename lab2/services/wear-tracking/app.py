import json
import uuid
from datetime import date

import asyncpg
from fastapi import HTTPException
from pydantic import BaseModel

from common.svc import SECONDS_PER_MINUTE, create_app, now, to_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS wear_sessions (
    id          uuid PRIMARY KEY,
    patient_id  uuid NOT NULL,
    prosthesis  text NOT NULL,
    started_at  timestamptz NOT NULL,
    ended_at    timestamptz,
    status      text NOT NULL,
    regimen     jsonb NOT NULL,
    source      text NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_one_active_session
    ON wear_sessions(patient_id) WHERE status = 'Active';
"""

app, svc = create_app("wear-tracking-service", schema=SCHEMA)


class StartSessionIn(BaseModel):
    patientId: uuid.UUID
    prosthesisId: str = "default"
    source: str = "MobileApp"


def _session(r) -> dict:
    d = to_json(r)
    d["regimen"] = json.loads(r["regimen"])
    return {
        "id": d["id"], "patientId": d["patient_id"], "prosthesisId": d["prosthesis"],
        "startedAt": d["started_at"], "endedAt": d["ended_at"], "status": d["status"],
        "source": d["source"], "regimen": d["regimen"],
    }


@app.post("/wear-sessions", status_code=201)
async def start_session(body: StartSessionIn):
    resp = await svc.discovery.call("patient-profile-service", "GET", f"/patients/{body.patientId}/regimen")
    if resp.status_code == 404:
        raise HTTPException(422, "Patient has no prescribed wear regimen")
    resp.raise_for_status()
    regimen = resp.json()
    sid = uuid.uuid4()
    try:
        row = await svc.db.fetchrow(
            """INSERT INTO wear_sessions(id, patient_id, prosthesis, started_at, status, regimen, source)
               VALUES($1,$2,$3,$4,'Active',$5::jsonb,$6) RETURNING *""",
            sid, body.patientId, body.prosthesisId, now(), json.dumps(regimen), body.source,
        )
    except asyncpg.UniqueViolationError:
        raise HTTPException(409, "Patient already has an active wear session")
    session = _session(row)
    await svc.bus.publish("wear.session.started", {
        "sessionId": session["id"], "patientId": session["patientId"],
        "startedAt": session["startedAt"], "regimen": regimen,
    })
    session["regimenServedBy"] = resp.headers.get("x-served-by")
    return session


@app.post("/wear-sessions/{session_id}/stop")
async def stop_session(session_id: uuid.UUID):
    row = await svc.db.fetchrow(
        """UPDATE wear_sessions SET status='Completed', ended_at=now()
           WHERE id=$1 AND status='Active' RETURNING *""",
        session_id,
    )
    if not row:
        raise HTTPException(404, "Active session not found")
    elapsed = (row["ended_at"] - row["started_at"]).total_seconds()
    duration_min = round(elapsed / SECONDS_PER_MINUTE, 1)
    session = _session(row)
    session["durationMin"] = duration_min
    await svc.bus.publish("wear.session.ended", {
        "sessionId": session["id"], "patientId": session["patientId"], "durationMin": duration_min,
    })
    return session


@app.get("/wear-sessions/active")
async def active_session(patientId: uuid.UUID):
    row = await svc.db.fetchrow(
        "SELECT * FROM wear_sessions WHERE patient_id=$1 AND status='Active'", patientId
    )
    if not row:
        raise HTTPException(404, "No active session")
    return _session(row)


@app.get("/wear-days/{day}")
async def wear_day(day: date, patientId: uuid.UUID):
    # the day is counted in the patient's own time zone (patient-profile), not in a fixed one
    resp = await svc.discovery.call("patient-profile-service", "GET", f"/patients/{patientId}")
    if resp.status_code == 404:
        raise HTTPException(404, "Patient not found")
    resp.raise_for_status()
    tz = resp.json()["timezone"]
    rows = await svc.db.fetch(
        """SELECT * FROM wear_sessions
           WHERE patient_id=$1 AND (started_at AT TIME ZONE $3)::date = $2
           ORDER BY started_at""",
        patientId, day, tz,
    )
    sessions = [_session(r) for r in rows]
    total = sum(
        ((r["ended_at"] - r["started_at"]).total_seconds() / SECONDS_PER_MINUTE)
        for r in rows if r["ended_at"]
    )
    return {"patientId": str(patientId), "day": day.isoformat(), "timezone": tz, "sessions": sessions,
            "totalWearMin": round(total, 1)}
