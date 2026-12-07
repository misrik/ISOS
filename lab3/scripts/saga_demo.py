#!/usr/bin/env python3
import base64
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

GW = "http://localhost:8080"
RABBIT_API = "http://localhost:15672/api"
RABBIT_AUTH = "Basic " + base64.b64encode(b"guest:guest").decode()
ROOT = Path(__file__).resolve().parent.parent


def call(method, path, body=None, base=GW, headers=None, want_headers=False):
    req = urllib.request.Request(base + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            res = r.status, json.loads(r.read() or b"null"), r.headers
    except urllib.error.HTTPError as e:
        res = e.code, json.loads(e.read() or b"null"), e.headers
    return res if want_headers else res[:2]


def t(iso):
    return datetime.fromisoformat(iso).astimezone().strftime("%H:%M:%S.%f")[:-3]


def compose(*args):
    print(f"docker compose {' '.join(args)}")
    subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def patient(name, max_wear, brk):
    _, p = call("POST", "/api/patients", {"fullName": name})
    call("PUT", f"/api/patients/{p['id']}/regimen",
         {"maxContinuousWearMin": max_wear, "breakDurationMin": brk, "dailyTargetMin": 480})
    print(f"patient {p['id'][:8]}…  regimen: continuous wear {max_wear} min, break {brk} min")
    return p["id"]


def start_and_wait(pid, wait=15):
    st, s = call("POST", "/api/wear-sessions", {"patientId": pid})
    print(f"POST /api/wear-sessions -> HTTP {st}  status={s['status']}  sagaId={s['sagaId'][:8]}…")
    t0 = time.time()
    while time.time() - t0 < wait:
        time.sleep(0.3)
        _, s = call("GET", f"/api/wear-sessions/{s['id']}")
        if s["status"] != "Pending":
            break
    print(f"after {time.time() - t0:.1f} s: status={s['status']}" +
          (f"  cancelReason=«{s['cancelReason']}»" if s["cancelReason"] else ""))
    return s


def show_saga(s):
    saga = s["saga"]
    print(f"\nSAGA log {saga['id'][:8]}… (state={saga['state']}):")
    for x in saga["log"]:
        det = json.dumps(x["details"], ensure_ascii=False)
        print(f"  {t(x['at'])}  {x['step']:<20} {det[:88]}")


def stats(svc_path):
    _, r = call("GET", svc_path)
    return r


mode = sys.argv[1] if len(sys.argv) > 1 else "success"

if mode == "success":
    pid = patient("Patient SAGA-OK", 120, 15)
    s = start_and_wait(pid)
    show_saga(s)
    _, rem = call("GET", f"/api/reminders?patientId={pid}")
    print(f"\nreminder-service: {len(rem)} reminder(s), status={rem[0]['status']}, due={t(rem[0]['due_at'])}")

elif mode == "dlq":
    pid = patient("Patient SAGA-DLQ", 30, 45)
    s = start_and_wait(pid)
    show_saga(s)
    _, rem = call("GET", f"/api/reminders?patientId={pid}")
    print(f"\nreminder-service: {len(rem)} reminders (participant transaction rolled back)")
    time.sleep(0.5)
    _, n = call("GET", f"/api/notifications?patientId={pid}")
    for x in n:
        print(f"notification [{x['channel']}] «{x['text']}»")

elif mode == "timeout":
    pid = patient("Patient SAGA-TIMEOUT", 120, 15)
    compose("stop", "reminder-service")
    time.sleep(1)
    s = start_and_wait(pid, wait=20)
    show_saga(s)
    compose("start", "reminder-service")
    print("...reminder-service is running again and drains its queue (late reply)")
    time.sleep(8)
    _, s = call("GET", f"/api/wear-sessions/{s['id']}")
    show_saga(s)
    _, rem = call("GET", f"/api/reminders?patientId={pid}")
    print(f"\nreminder-service: " + ", ".join(f"{r['kind']} status={r['status']}" for r in rem))

elif mode == "outbox":
    compose("stop", "rabbitmq")
    time.sleep(2)
    st, p = call("POST", "/api/patients", {"fullName": "Patient OUTBOX"})
    print(f"POST /api/patients -> HTTP {st} (broker is down, but the transaction is committed) id={p['id'][:8]}…")
    st, r = call("PUT", f"/api/patients/{p['id']}/regimen",
                 {"maxContinuousWearMin": 120, "breakDurationMin": 15, "dailyTargetMin": 480})
    print(f"PUT  /api/patients/…/regimen -> HTTP {st}")
    time.sleep(3)
    print("outbox patient-profile-service:", json.dumps(stats("/api/outbox/patient-profile-service") or {}, ensure_ascii=False))
    compose("start", "rabbitmq")
    print("...waiting for reconnection and the outbox relay")
    for _ in range(40):
        time.sleep(1)
        _, rep = call("GET", f"/api/reports/daily?patientId={p['id']}")
        if rep and rep.get("eventsByType"):
            break
    print("outbox patient-profile-service:", json.dumps(stats("/api/outbox/patient-profile-service") or {}, ensure_ascii=False))
    print("events received by reporting-service:", json.dumps(rep.get("eventsByType"), ensure_ascii=False))

elif mode == "inbox":
    pid = patient("Patient INBOX", 120, 15)
    event = {"eventId": "11111111-2222-4333-8444-555555555555", "type": "discomfort.high_detected",
             "occurredAt": datetime.now().astimezone().isoformat(), "source": "saga_demo.py",
             "data": {"patientId": pid, "wearSessionId": None, "score": 9, "severity": "severe",
                      "type": "pain", "location": "distal"}}
    for i in (1, 2, 3):
        st, r = call("POST", "/exchanges/%2F/prosthesis.events/publish", base=RABBIT_API,
                     headers={"Authorization": RABBIT_AUTH},
                     body={"properties": {"message_id": event["eventId"], "delivery_mode": 2,
                                          "content_type": "application/json"},
                           "routing_key": event["type"], "payload": json.dumps(event),
                           "payload_encoding": "string"})
        print(f"publish #{i} of the same eventId={event['eventId'][:8]} -> routed={r['routed']}")
    time.sleep(2)
    _, n = call("GET", f"/api/notifications?patientId={pid}")
    _, rem = call("GET", f"/api/reminders?patientId={pid}")
    print(f"notification-service: {len(n)} notifications; reminder-service: {len(rem)} unscheduled breaks")

elif mode == "lock":
    # optimistic lock between two clients (e.g. the clinician's web app and the patient's phone)
    pid = patient("Patient LOCK", 120, 15)
    s = start_and_wait(pid)
    st, s, h = call("GET", f"/api/wear-sessions/{s['id']}", want_headers=True)
    print(f"\nclient A: GET  /api/wear-sessions/{s['id'][:8]}… -> status={s['status']} version={s['version']} ETag={h['ETag']}")
    print(f"client B: GET  /api/wear-sessions/{s['id'][:8]}… -> status={s['status']} version={s['version']} ETag={h['ETag']}")
    etag = h["ETag"]
    st, r, h2 = call("POST", f"/api/wear-sessions/{s['id']}/stop", headers={"If-Match": etag}, want_headers=True)
    print(f"client A: POST …/stop  If-Match: {etag} -> HTTP {st} status={r['status']} new ETag={h2.get('ETag')}")
    st, r = call("POST", f"/api/wear-sessions/{s['id']}/stop", headers={"If-Match": etag})
    print(f"client B: POST …/stop  If-Match: {etag} -> HTTP {st} {r['detail']}")
    st, r = call("POST", f"/api/wear-sessions/{s['id']}/stop")
    print(f"client C: POST …/stop  (no If-Match)    -> HTTP {st} {r['detail']}")
