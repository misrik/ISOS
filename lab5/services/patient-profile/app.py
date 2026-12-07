import uuid

from fastapi import HTTPException
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from common.security import ensure_patient_access, own_patient_filter
from common.svc import create_app, outbox_add, to_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id          uuid PRIMARY KEY,
    full_name   text NOT NULL,
    timezone    text NOT NULL,
    clinician   text,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS regimens (
    patient_id              uuid PRIMARY KEY REFERENCES patients(id),
    max_continuous_wear_min int  NOT NULL,
    break_duration_min      int  NOT NULL,
    daily_target_min        int  NOT NULL,
    prescribed_at           timestamptz NOT NULL DEFAULT now()
);
"""

app, svc = create_app("patient-profile-service", schema=SCHEMA)


class PatientIn(BaseModel):
    # Keycloak user id of the patient's account: it becomes the patient id, so the patient can later
    # access only this record (claim sub == patientId). Omitted for patients without an account.
    accountId: uuid.UUID | None = None
    fullName: str
    timezone: str = "Europe/Kyiv"          # IANA name; daily reports and wear days are counted in it
    clinician: str | None = None

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("unknown time zone, expected an IANA name like Europe/Kyiv")
        return v


class RegimenIn(BaseModel):
    maxContinuousWearMin: int = Field(gt=0, le=24 * 60)
    breakDurationMin: int = Field(gt=0, le=240)
    dailyTargetMin: int = Field(gt=0, le=24 * 60)


def _regimen(r) -> dict:
    return {
        "maxContinuousWearMin": r["max_continuous_wear_min"],
        "breakDurationMin": r["break_duration_min"],
        "dailyTargetMin": r["daily_target_min"],
        "prescribedAt": to_json(r["prescribed_at"]),
    }


@app.post("/patients", status_code=201)
async def register_patient(body: PatientIn):
    pid = body.accountId or uuid.uuid4()
    async with svc.db.acquire() as conn, conn.transaction():
        row = await conn.fetchrow(
            """INSERT INTO patients(id, full_name, timezone, clinician) VALUES($1,$2,$3,$4)
               ON CONFLICT (id) DO NOTHING RETURNING *""",
            pid, body.fullName, body.timezone, body.clinician,
        )
        if row is None:
            raise HTTPException(409, "Patient with this account is already registered")
        patient = {"id": str(pid), "fullName": row["full_name"], "timezone": row["timezone"],
                   "clinician": row["clinician"]}
        await outbox_add(conn, "profile.patient.registered", {"patientId": str(pid), **patient})
    return patient


@app.get("/patients")
async def search_patients(name: str = "", limit: int = 10):
    own = own_patient_filter()                        # a patient finds only their own record
    rows = await svc.db.fetch(
        """SELECT p.id, p.full_name, p.timezone, p.clinician, r.patient_id IS NOT NULL AS has_regimen
           FROM patients p LEFT JOIN regimens r ON r.patient_id = p.id
           WHERE p.full_name ILIKE '%' || $1 || '%' AND ($3::text IS NULL OR p.id::text = $3)
           ORDER BY p.created_at LIMIT $2""",
        name.strip(), min(limit, 50), own)
    return [{"id": str(r["id"]), "fullName": r["full_name"], "timezone": r["timezone"],
             "clinician": r["clinician"], "hasRegimen": r["has_regimen"]} for r in rows]


@app.get("/patients/{patient_id}")
async def get_patient(patient_id: uuid.UUID):
    ensure_patient_access(patient_id)
    row = await svc.db.fetchrow("SELECT * FROM patients WHERE id=$1", patient_id)
    if not row:
        raise HTTPException(404, "Patient not found")
    reg = await svc.db.fetchrow("SELECT * FROM regimens WHERE patient_id=$1", patient_id)
    return {"id": str(row["id"]), "fullName": row["full_name"], "timezone": row["timezone"],
            "clinician": row["clinician"], "regimen": _regimen(reg) if reg else None}


@app.put("/patients/{patient_id}/regimen")
async def prescribe_regimen(patient_id: uuid.UUID, body: RegimenIn):
    async with svc.db.acquire() as conn, conn.transaction():
        return await _prescribe(conn, patient_id, body)


async def _prescribe(conn, patient_id, body):
    if not await conn.fetchval("SELECT 1 FROM patients WHERE id=$1", patient_id):
        raise HTTPException(404, "Patient not found")
    row = await conn.fetchrow(
        """INSERT INTO regimens(patient_id, max_continuous_wear_min, break_duration_min, daily_target_min)
           VALUES($1,$2,$3,$4)
           ON CONFLICT (patient_id) DO UPDATE SET max_continuous_wear_min=EXCLUDED.max_continuous_wear_min,
               break_duration_min=EXCLUDED.break_duration_min, daily_target_min=EXCLUDED.daily_target_min,
               prescribed_at=now()
           RETURNING *""",
        patient_id, body.maxContinuousWearMin, body.breakDurationMin, body.dailyTargetMin,
    )
    regimen = _regimen(row)
    await outbox_add(conn, "profile.regimen.prescribed", {"patientId": str(patient_id), **regimen})
    return {"patientId": str(patient_id), **regimen}


@app.get("/patients/{patient_id}/regimen")
async def get_regimen(patient_id: uuid.UUID):
    ensure_patient_access(patient_id)
    row = await svc.db.fetchrow("SELECT * FROM regimens WHERE patient_id=$1", patient_id)
    if not row:
        raise HTTPException(404, "No wear regimen prescribed")
    return {"patientId": str(patient_id), **_regimen(row)}
