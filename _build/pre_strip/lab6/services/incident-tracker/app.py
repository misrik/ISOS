"""incident-tracker – ЛР6: проста система інцидент-тікетів (аналог Jira для навчального стенда).

n8n створює тікет на кожен алерт (firing) і закриває його, коли алерт розв'язано (resolved).
Тікет ідентифікується fingerprint алерту Alertmanager, тому повторні сповіщення не створюють дублікатів.
"""
import html
import uuid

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
    starts_at    text,                            -- startsAt алерту = ідентифікатор інциденту
    service      text,
    container    text,
    description  text,
    triage       text,                            -- аналіз від LLM (AIOps)
    remediation  text,                            -- автоматична дія
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    resolved_at  timestamptz
);
"""

app, svc = create_app("incident-tracker", schema=SCHEMA, use_bus=False)


class TicketIn(BaseModel):
    fingerprint: str
    status: str                       # firing | resolved
    title: str
    severity: str = "warning"
    service: str | None = None
    container: str | None = None
    description: str | None = None
    triage: str | None = None
    remediation: str | None = None
    startsAt: str | None = None


@app.post("/tickets")
async def upsert(t: TicketIn):
    """Ідемпотентне оновлення за fingerprint; startsAt розрізняє повторні інциденти того самого алерту.
    resolved може прийти раніше за створення тікета (паралельні виконання n8n) – це враховано."""
    row = await svc.db.fetchrow("SELECT * FROM tickets WHERE fingerprint=$1", t.fingerprint)
    same = row is not None and row["starts_at"] == t.startsAt
    if t.status == "resolved":
        if row and row["status"] == "Open":
            row = await svc.db.fetchrow(
                """UPDATE tickets SET status='Resolved', resolved_at=now(), updated_at=now()
                   WHERE id=$1 RETURNING *""", row["id"])
            log.info("Ticket %s closed (alert resolved)", row["key"])
            return to_json(row)
        if row is None:   # resolved прийшов раніше за firing-гілку з LLM-тріажем
            row = await svc.db.fetchrow(
                """WITH n AS (SELECT nextval(pg_get_serial_sequence('tickets', 'id')) AS id)
                   INSERT INTO tickets(id, key, fingerprint, title, severity, status, starts_at, resolved_at)
                   SELECT n.id, 'INC-' || n.id, $1, $2, $3, 'Resolved', $4, now() FROM n
                   ON CONFLICT (fingerprint) DO UPDATE SET status='Resolved', resolved_at=now(), updated_at=now()
                   RETURNING *""", t.fingerprint, t.title, t.severity, t.startsAt)
            return to_json(row)
        return {"detail": "already resolved"}
    if row and (row["status"] == "Open" or same):   # той самий інцидент: доповнити тріаж/дію
        row = await svc.db.fetchrow(
            """UPDATE tickets SET triage=coalesce($2, triage), remediation=coalesce($3, remediation),
                      service=coalesce(service, $4), container=coalesce(container, $5),
                      description=coalesce(description, $6), updated_at=now() WHERE id=$1 RETURNING *""",
            row["id"], t.triage, t.remediation, t.service, t.container, t.description)
        return to_json(row)
    if row:   # той самий алерт спрацював знову (новий startsAt) – перевідкрити
        row = await svc.db.fetchrow(
            """UPDATE tickets SET triage=coalesce($2, triage), remediation=coalesce($3, remediation),
                      updated_at=now() WHERE id=$1 RETURNING *""", row["id"], t.triage, t.remediation)
        return to_json(row)
    if row:   # той самий алерт спрацював знову – перевідкрити
        row = await svc.db.fetchrow(
            """UPDATE tickets SET status='Open', resolved_at=NULL, updated_at=now(), triage=$2, remediation=$3,
                      starts_at=$4 WHERE id=$1 RETURNING *""", row["id"], t.triage, t.remediation, t.startsAt)
        return to_json(row)
    # номер тікета – з послідовності (атомарно); паралельний resolved для того самого fingerprint не дублює тікет
    row = await svc.db.fetchrow(
        """WITH n AS (SELECT nextval(pg_get_serial_sequence('tickets', 'id')) AS id)
           INSERT INTO tickets(id, key, fingerprint, title, severity, status, service, container, description,
                               triage, remediation, starts_at)
           SELECT n.id, 'INC-' || n.id, $1, $2, $3, 'Open', $4, $5, $6, $7, $8, $9 FROM n
           ON CONFLICT (fingerprint) DO UPDATE SET triage=coalesce(EXCLUDED.triage, tickets.triage),
               service=EXCLUDED.service, container=EXCLUDED.container, description=EXCLUDED.description,
               updated_at=now()
           RETURNING *""",
        t.fingerprint, t.title, t.severity, t.service, t.container, t.description, t.triage, t.remediation,
        t.startsAt)
    log.info("Ticket %s created [%s] %s", row["key"], t.severity, t.title)
    return to_json(row)


@app.get("/tickets")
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
