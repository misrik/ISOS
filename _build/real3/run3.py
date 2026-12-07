"""ЛР3: справжні скріншоти вікон Terminal для звіту."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "real2"))
from realshot import shot  # noqa

LAB = "/Users/polinka/soa/lab3"
OUT = Path(__file__).parent / "png"
T = "zsh — lab3"
SVC = "patient-profile-service wear-tracking-service discomfort-service reminder-service notification-service reporting-service"
LOGS = f'docker compose logs -t --no-log-prefix --since {{}} {SVC} | sort | cut -d" " -f2- | cut -c1-200'


def S(name, cmds, cols, rows):
    shot(name, cmds, LAB, cols, rows, out_dir=OUT, title=T)


S("t3_success", ["python3 scripts/saga_demo.py success"], 150, 16)
S("t3_success_logs", [LOGS.format("25s") + ' | grep -E "SAGA|OUTBOX|AMQP" | grep -vE "reporting|profile\\.|notification|unavailable"'], 205, 22)
S("t3_dlq", ["python3 scripts/saga_demo.py dlq",
             LOGS.format("8s") + ' | grep -E "Processing failed|wear-tracking-service.dlq|SAGA|cancelled\\] eventId" | grep -vE "reporting|OUTBOX: stored"'],
  205, 34)
S("t3_dlq_msg", ['curl -s -u guest:guest localhost:15672/api/queues/%2F/prosthesis.dead-letter/get -H "content-type: application/json" '
                 '-d \'{"count":1,"ackmode":"ack_requeue_true","encoding":"auto"}\' | jq \'.[0] | {routing_key, exchange, '
                 'x_death: .properties.headers["x-death"], payload: (.payload | fromjson | {eventId, type, source, data})}\''],
  150, 50)
S("t3_timeout", ["python3 scripts/saga_demo.py timeout",
                 LOGS.format("25s") + ' | grep -E "SAGA|Session .*cancelled|reminder scheduled|reminder.scheduled\\] eventId" | grep -vE "reporting|OUTBOX: stored|relay"'],
  205, 50)
S("t3_outbox", ["python3 scripts/saga_demo.py outbox",
                f'docker compose logs -t --no-log-prefix --since 30s patient-profile-service reporting-service | sort | cut -d" " -f2- | cut -c1-200 '
                '| grep -E "patient-profile.*(OUTBOX|restored|broker unavailable \\(|lost)|reporting.*(restored|consume.*profile\\.)"'],
  205, 40)
S("t3_inbox", ["python3 scripts/saga_demo.py inbox", LOGS.format("15s") + " | grep 11111111"], 205, 30)
Q = 'docker compose exec -T postgres psql -U postgres -d {} -c "{}"'
S("t3_psql", [Q.format("profile_db", "SELECT left(id::text,8) AS id, routing_key, to_char(created_at AT TIME ZONE 'Europe/Kyiv','HH24:MI:SS.MS') AS created, "
                       "to_char(published_at AT TIME ZONE 'Europe/Kyiv','HH24:MI:SS.MS') AS published, attempts, coalesce(last_error,'') AS last_error "
                       "FROM outbox ORDER BY created_at DESC LIMIT 8"),
              Q.format("wear_db", "SELECT left(s.id::text,8) AS saga, s.state, w.status AS session, coalesce(s.reason,'') AS reason "
                       "FROM sagas s JOIN wear_sessions w ON w.id=s.session_id ORDER BY s.created_at"),
              Q.format("notification_db", "SELECT left(message_id::text,8) AS message_id, routing_key, queue, "
                       "to_char(received_at AT TIME ZONE 'Europe/Kyiv','HH24:MI:SS.MS') AS received FROM inbox ORDER BY received_at DESC LIMIT 6")],
  175, 50)
S("t3_lock", ["python3 scripts/saga_demo.py lock"], 150, 14)
print("DONE")
