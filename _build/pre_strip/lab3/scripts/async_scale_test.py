#!/usr/bin/env python3
"""Асинхронна взаємодія при кількох інстансах споживача (competing consumers).

Створює N пацієнтів і стартує для кожного сесію носіння. Подію wear.session.started
з черги reminder-service.events отримує рівно ОДИН з інстансів reminder-service –
RabbitMQ розподіляє повідомлення між споживачами черги по черзі (round-robin).
"""
import collections
import json
import sys
import time
import urllib.request

GW = "http://localhost:8080"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 6


def call(method, path, body=None):
    req = urllib.request.Request(GW + path, method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.load(r), r.headers.get("X-Served-By")


patients = []
for i in range(1, N + 1):
    p, _ = call("POST", "/api/patients", {"fullName": f"Test patient {i}"})
    call("PUT", f"/api/patients/{p['id']}/regimen",
         {"maxContinuousWearMin": 600, "breakDurationMin": 15, "dailyTargetMin": 480})
    s, by = call("POST", "/api/wear-sessions", {"patientId": p["id"]})
    patients.append((p["id"], by))
time.sleep(1.5)

print(f"{'#':<3}{'session created by (HTTP)':<38}{'event handled by (AMQP)':<34}")
counter = collections.Counter()
for i, (pid, by) in enumerate(patients, 1):
    reminders, _ = call("GET", f"/api/reminders?patientId={pid}")
    handled = reminders[0]["handled_by"] if reminders else "—"
    counter[handled] += 1
    print(f"{i:<3}{by:<38}{handled:<34}")
print("\nwear.session.started events per reminder-service instance:")
for k, v in sorted(counter.items()):
    print(f"  {k}: {v}")
