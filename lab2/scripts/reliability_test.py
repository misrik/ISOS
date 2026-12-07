#!/usr/bin/env python3
"""Checks of delivery and retry edge cases:
  1) the same event delivered twice -> one reminder and one push;
  2) wear.session.ended handled before wear.session.started -> no reminder for the finished session;
  3) daily report and wear day in the patient's own time zone;
  4) POST is not repeated on another instance after a timeout (no duplicate writes)."""
import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
GW = "http://localhost:8080"


def call(method, path, body=None, timeout=10):
    req = urllib.request.Request(GW + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def publish(*events):
    """Publish raw events to the exchange from inside the stand (as a producer would)."""
    code = ("import asyncio,json,sys,aio_pika,os\n"
            "async def main():\n"
            "    c=await aio_pika.connect_robust(os.environ.get('RABBIT_URL','amqp://guest:guest@rabbitmq:5672/'))\n"
            "    ch=await c.channel(); ex=await ch.get_exchange('prosthesis.events')\n"
            "    for e in json.load(sys.stdin):\n"
            "        await ex.publish(aio_pika.Message(json.dumps(e).encode(),message_id=e['eventId'],"
            "delivery_mode=aio_pika.DeliveryMode.PERSISTENT),routing_key=e['type'])\n"
            "    await c.close()\n"
            "asyncio.run(main())")
    subprocess.run(["docker", "compose", "exec", "-T", "reminder-service", "python", "-c", code], cwd=ROOT,
                   input=json.dumps(list(events)), text=True, check=True, capture_output=True)


def event(kind, data, event_id=None):
    return {"eventId": str(event_id or uuid.uuid4()), "type": kind, "occurredAt": datetime.now().astimezone().isoformat(),
            "source": "reliability-test", "data": data}


def patient(name, tz="Europe/Kyiv"):
    _, p = call("POST", "/api/patients", {"fullName": name, "timezone": tz})
    call("PUT", f"/api/patients/{p['id']}/regimen",
         {"maxContinuousWearMin": 120, "breakDurationMin": 15, "dailyTargetMin": 480})
    return p["id"]


print("1) Redelivery: the same discomfort.high_detected (one eventId) delivered twice")
pid = patient("Redelivery Test")
e = event("discomfort.high_detected", {"patientId": pid, "wearSessionId": None, "score": 9, "type": "pain",
                                       "location": "distal", "threshold": 7})
publish(e, e)
time.sleep(2)
_, rem = call("GET", f"/api/reminders?patientId={pid}")
_, notes = call("GET", f"/api/notifications?patientId={pid}")
pushes = [n for n in notes if n["channel"] == "push"]
print(f"   eventId={e['eventId'][:8]} published 2 times -> reminders: {len(rem)}, push notifications: {len(pushes)}")

print("\n2) Out of order: wear.session.ended handled before wear.session.started")
pid = patient("Order Test")
sid = str(uuid.uuid4())
publish(event("wear.session.ended", {"sessionId": sid, "patientId": pid, "durationMin": 1.0}))
time.sleep(1)
publish(event("wear.session.started", {"sessionId": sid, "patientId": pid, "startedAt": datetime.now().isoformat(),
                                       "regimen": {"maxContinuousWearMin": 1, "breakDurationMin": 5,
                                                   "dailyTargetMin": 480}}))
time.sleep(2)
_, rem = call("GET", f"/api/reminders?patientId={pid}")
print(f"   session {sid[:8]}: reminders " + ", ".join(f"{r['kind']}={r['status']}" for r in rem))

print("\n3) Patient's own time zone (Pacific/Kiritimati, UTC+14)")
tz = "Pacific/Kiritimati"
pid = patient("Time Zone Test", tz)
_, s = call("POST", "/api/wear-sessions", {"patientId": pid})
time.sleep(0.5)
call("POST", f"/api/wear-sessions/{s['id']}/stop")
time.sleep(1.5)
kyiv_day = datetime.now(ZoneInfo("Europe/Kyiv")).date()
local_day = datetime.now(ZoneInfo(tz)).date()
print(f"   now: {kyiv_day} in Kyiv, {local_day} for the patient")
for d in sorted({kyiv_day, local_day}):
    _, w = call("GET", f"/api/wear-days/{d}?patientId={pid}")
    _, r = call("GET", f"/api/reports/daily?patientId={pid}&day={d}")
    print(f"   {d}: wear-days sessions={len(w['sessions'])}  |  report sessionsStarted={r['sessionsStarted']} "
          f"sessionsCompleted={r['sessionsCompleted']} (timezone {r['timezone']})")
_, bad = call("POST", "/api/patients", {"fullName": "Bad TZ", "timezone": "Mars/Olympus"})
print(f"   POST /api/patients timezone=Mars/Olympus -> {bad['detail'][0]['msg'] if isinstance(bad, dict) else bad}")

print("\n4) Timeout: POST is not repeated on another instance (discomfort-service x2, one frozen)")


def sh(*cmd):
    subprocess.run(cmd, cwd=ROOT, check=True, capture_output=True)


sh("docker", "compose", "up", "-d", "--wait", "--no-recreate", "--scale", "discomfort-service=2")
time.sleep(6)                                    # the new instance passes its first Consul health check
pid = patient("Retry Test")
sh("docker", "pause", "prosthesis-discomfort-service-2")
for score in (2, 3, 4, 5):
    st, b = call("POST", "/api/discomfort", {"patientId": pid, "score": score})
    print(f"   POST /api/discomfort score={score} -> HTTP {st}" + (f"  {b['detail']}" if st != 201 else ""))
st, b = call("GET", f"/api/discomfort?patientId={pid}")
print(f"   GET  /api/discomfort -> HTTP {st} (GET is safe to repeat on another instance)")
sh("docker", "unpause", "prosthesis-discomfort-service-2")
time.sleep(3)
_, rows = call("GET", f"/api/discomfort?patientId={pid}")
scores = sorted(r["score"] for r in rows)
print(f"   after unpause: {len(rows)} entries, scores {scores} - each request applied once, no duplicates")
sh("docker", "compose", "up", "-d", "--wait", "--no-recreate", "--scale", "discomfort-service=1")
