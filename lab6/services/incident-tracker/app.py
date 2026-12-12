import html
import os
import secrets

from fastapi import Depends, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from common.svc import create_app, log, to_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id           serial PRIMARY KEY,
    key          text UNIQUE NOT NULL,            -- INC-1, INC-2 …
    fingerprint  text UNIQUE NOT NULL,
    title        text NOT NULL,
    severity     text NOT NULL,
    status       text NOT NULL,                   -- Open | Resolved
    starts_at    text,
    service      text,
    container    text,
    description  text,
    triage       text,
    remediation  text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    resolved_at  timestamptz
);
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS alertname text;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS correlated_with text;   -- key of the first ticket of the alert burst
"""

# Alert correlation: one fault often fires the same alert on several services at once (a slow shard raises p99 of
# every caller). Only the first ticket of such a burst goes to the LLM; the rest point to it, so the CPU-bound
# LLM gets one request per incident instead of one per symptom.
BURST = "10 minutes"


app, svc = create_app("incident-tracker", schema=SCHEMA, use_bus=False)

# The tracker is an operations tool outside the Keycloak realm of the application (AUTH_MODE=off), so its API
# is protected with a separate service token that only n8n has; the HTML board is published on localhost only.
API_TOKEN = os.environ["INCIDENT_API_TOKEN"]


def require_token(authorization: str = Header(default="")) -> None:
    if not secrets.compare_digest(authorization, f"Bearer {API_TOKEN}"):
        raise HTTPException(401, "service token required", headers={"WWW-Authenticate": 'Bearer realm="incidents"'})


class TicketIn(BaseModel):
    fingerprint: str
    status: str                       # firing | resolved
    title: str
    severity: str = "warning"
    service: str | None = None
    container: str | None = None
    description: str | None = None
    alertname: str | None = None
    triage: str | None = None
    remediation: str | None = None
    startsAt: str | None = None


async def correlate(conn, row, alertname: str | None):
    """Link a newly opened ticket to the open root ticket of the same alert burst (if there is one)."""
    if not alertname:
        return row
    await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", alertname)
    root = await conn.fetchval(
        f"""SELECT key FROM tickets WHERE alertname=$1 AND status='Open' AND correlated_with IS NULL AND id<>$2
              AND updated_at > now() - interval '{BURST}' ORDER BY id LIMIT 1""", alertname, row["id"])
    # updated_at, not created_at: a reopened ticket (same alert fingerprint firing again) is old by creation time
    if root is None:
        return row
    log.info("Ticket %s correlated with %s (%s burst)", row["key"], root, alertname)
    return await conn.fetchrow(
        """UPDATE tickets SET alertname=$2, correlated_with=$3, triage=coalesce(triage, $4) WHERE id=$1 RETURNING *""",
        row["id"], alertname, root, f"Correlated with {root} (same {alertname} burst) - see its AI triage")


@app.post("/tickets", dependencies=[Depends(require_token)])
async def upsert(t: TicketIn):
    async with svc.db.acquire() as conn, conn.transaction():
        return await _upsert(conn, t)


async def _upsert(conn, t: TicketIn):
    row = await conn.fetchrow("SELECT * FROM tickets WHERE fingerprint=$1", t.fingerprint)
    same = row is not None and row["starts_at"] == t.startsAt
    if t.status == "resolved":
        if row and row["status"] == "Open":
            row = await conn.fetchrow(
                """UPDATE tickets SET status='Resolved', resolved_at=now(), updated_at=now()
                   WHERE id=$1 RETURNING *""", row["id"])
            log.info("Ticket %s closed (alert resolved)", row["key"])
            return to_json(row)
        if row is None:
            row = await conn.fetchrow(
                """WITH n AS (SELECT nextval(pg_get_serial_sequence('tickets', 'id')) AS id)
                   INSERT INTO tickets(id, key, fingerprint, title, severity, status, starts_at, resolved_at)
                   SELECT n.id, 'INC-' || n.id, $1, $2, $3, 'Resolved', $4, now() FROM n
                   ON CONFLICT (fingerprint) DO UPDATE SET status='Resolved', resolved_at=now(), updated_at=now()
                   RETURNING *""", t.fingerprint, t.title, t.severity, t.startsAt)
            return to_json(row)
        return {"detail": "already resolved"}
    if row and (row["status"] == "Open" or same):
        row = await conn.fetchrow(
            """UPDATE tickets SET triage=CASE WHEN triage IS NULL OR triage LIKE 'AI triage unavailable%'
                                         THEN coalesce($2, triage) ELSE triage END,
                      remediation=coalesce($3, remediation),
                      service=coalesce(service, $4), container=coalesce(container, $5),
                      description=coalesce(description, $6), updated_at=now() WHERE id=$1 RETURNING *""",
            row["id"], t.triage, t.remediation, t.service, t.container, t.description)
        return to_json(row)
    if row:
        row = await conn.fetchrow(
            """UPDATE tickets SET status='Open', resolved_at=NULL, updated_at=now(), triage=$2, remediation=$3,
                      starts_at=$4, alertname=$5, correlated_with=NULL WHERE id=$1 RETURNING *""",
            row["id"], t.triage, t.remediation, t.startsAt, t.alertname)
        return to_json(await correlate(conn, row, t.alertname))
    row = await conn.fetchrow(
        """WITH n AS (SELECT nextval(pg_get_serial_sequence('tickets', 'id')) AS id)
           INSERT INTO tickets(id, key, fingerprint, title, severity, status, service, container, description,
                               triage, remediation, starts_at, alertname)
           SELECT n.id, 'INC-' || n.id, $1, $2, $3, 'Open', $4, $5, $6, $7, $8, $9, $10 FROM n
           ON CONFLICT (fingerprint) DO UPDATE SET triage=coalesce(EXCLUDED.triage, tickets.triage),
               service=EXCLUDED.service, container=EXCLUDED.container, description=EXCLUDED.description,
               updated_at=now()
           RETURNING *""",
        t.fingerprint, t.title, t.severity, t.service, t.container, t.description, t.triage, t.remediation,
        t.startsAt, t.alertname)
    log.info("Ticket %s created [%s] %s", row["key"], t.severity, t.title)
    return to_json(await correlate(conn, row, t.alertname))


@app.get("/tickets/known", dependencies=[Depends(require_token)])
async def known(fingerprint: str, startsAt: str = ""):
    row = await svc.db.fetchrow("SELECT status, starts_at FROM tickets WHERE fingerprint=$1", fingerprint)
    return {"known": bool(row and (row["status"] == "Open" or row["starts_at"] == startsAt))}


@app.get("/tickets", dependencies=[Depends(require_token)])
async def list_tickets():
    return [to_json(r) for r in await svc.db.fetch("SELECT * FROM tickets ORDER BY id DESC")]


@app.get("/", response_class=HTMLResponse)
async def board():
    rows = await svc.db.fetch("SELECT * FROM tickets ORDER BY id DESC")
    color = {"critical": "#b91c1c", "warning": "#b45309"}
    tr = "".join(
        f"<tr><td><b>{r['key']}</b></td><td style='color:{color.get(r['severity'], '#333')}'>{r['severity']}</td>"
        f"<td>{'🟢 Resolved' if r['status'] == 'Resolved' else '🔴 Open'}</td><td>{html.escape(r['title'])}</td>"
        f"<td>{html.escape(r['triage'] or '')}</td><td>{html.escape(r['remediation'] or '—')}</td>"
        f"<td>{r['created_at'].astimezone().strftime('%H:%M:%S')}</td>"
        f"<td>{r['resolved_at'].astimezone().strftime('%H:%M:%S') if r['resolved_at'] else ''}</td></tr>"
        for r in rows)
    return ("<!doctype html><meta charset='utf-8'><title>Incidents</title>"
            "<body style='font-family:sans-serif;margin:24px'><h2>Incidents (created by n8n from alerts)</h2>"
            "<table border='1' cellpadding='6' style='border-collapse:collapse;font-size:14px'>"
            "<tr><th>Ticket</th><th>Severity</th><th>Status</th><th>Alert</th><th>AI triage</th>"
            f"<th>Auto action</th><th>Created</th><th>Closed</th></tr>{tr}</table></body>")
