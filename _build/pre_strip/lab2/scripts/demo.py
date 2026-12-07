#!/usr/bin/env python3
"""Наскрізний сценарій через API Gateway (тільки стандартна бібліотека Python).

  1. синхронний ланцюжок /api/chain (кожен сервіс дописує себе до рядка)
  2. реєстрація пацієнта і призначення режиму носіння
  3. старт сесії носіння (wear-tracking -> patient-profile, sync)
  4. дві оцінки дискомфорту (discomfort -> wear-tracking, sync; події в RabbitMQ)
  5. очікування нагадування про перерву (reminder-service, async)
  6. завершення сесії і сповіщення (notification-service, async)
  7. денний звіт (reporting-service, async)

  python3 scripts/demo.py            – увесь сценарій
  python3 scripts/demo.py --part 3   – лише крок 3 (id пацієнта і сесії зберігаються між кроками)
"""
import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from datetime import datetime
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("--part", type=int, choices=range(1, 8))
ap.add_argument("--gateway", default="http://localhost:8080")
ARGS = ap.parse_args()
GW = ARGS.gateway
STATE = Path(__file__).with_name(".demo_state.json")    # стан між кроками: id пацієнта і сесії


def t(iso: str) -> str:
    """ISO-час -> локальний HH:MM:SS.mmm"""
    return datetime.fromisoformat(iso).astimezone().strftime("%H:%M:%S.%f")[:-3]


def call(method: str, path: str, body: dict | None = None, quiet: bool = False):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(GW + path, data=data, method=method,
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            status, headers, payload = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        status, headers, payload = e.code, e.headers, e.read()
    result = json.loads(payload) if payload else None
    if not quiet:
        print(f"\n{method} {urllib.parse.unquote_plus(path)}" + (f"  {json.dumps(body, ensure_ascii=False)}" if body else ""))
        print(f"  HTTP {status}  X-Gateway: {headers.get('X-Gateway')}  X-Served-By: {headers.get('X-Served-By')}")
    return status, result


def show(obj, keys=None):
    if keys:
        obj = {k: obj.get(k) for k in keys}
    print("  " + json.dumps(obj, ensure_ascii=False, indent=2).replace("\n", "\n  "))


def section(title):
    """Step name is kept in the code only; the output stays plain."""


def part1(st):
    section("1. Синхронний ланцюжок: client -> gateway -> discomfort -> wear-tracking -> patient-profile")
    _, r = call("GET", "/api/chain?" + urllib.parse.urlencode({"msg": "Hello from client"}))
    print("  msg:", r["msg"])
    for i, hop in enumerate(r["hops"], 1):
        print(f"  {i}. {hop['service']:<24} {hop['instance']}  {hop['ip']:<12} {hop['protocol']:<26} {t(hop['at'])}")


def part2(st):
    section("2. Реєстрація пацієнта та призначення режиму носіння (patient-profile-service)")
    _, p = call("POST", "/api/patients", {"fullName": "Oleh Ivanenko", "timezone": "Europe/Kyiv",
                                          "clinician": "Dr. Petrenko"})
    show(p)
    pid = st["pid"] = p["id"]
    _, reg = call("PUT", f"/api/patients/{pid}/regimen",
                  {"maxContinuousWearMin": 120, "breakDurationMin": 15, "dailyTargetMin": 480})
    show(reg)


def part3(st):
    pid = st["pid"]
    section("3. Старт сесії носіння (wear-tracking-service --HTTP--> patient-profile-service)")
    _, s = call("POST", "/api/wear-sessions", {"patientId": pid, "prosthesisId": "TT-socket-01"})
    show(s, ["id", "status", "startedAt", "regimen", "regimenServedBy"])
    sid = st["sid"] = s["id"]
    st, dup = call("POST", "/api/wear-sessions", {"patientId": pid})
    show(dup)


def part4(st):
    pid = st["pid"]
    section("4. Фіксація дискомфорту (discomfort-service --HTTP--> wear-tracking-service)")
    for score, typ, loc in [(4, "pressure", "distal"), (8, "chafing", "lateral")]:
        _, d = call("POST", "/api/discomfort", {"patientId": pid, "score": score, "type": typ,
                                                "location": loc, "note": "after a walk"})
        show(d, ["score", "severity", "wearSessionId", "alert", "activeSessionServedBy"])
    st, bad = call("POST", "/api/discomfort", {"patientId": pid, "score": 11})
    print("  ", bad["detail"][0]["msg"])


def part5(st):
    pid = st["pid"]
    section("5. Очікування нагадування про перерву (120 хв демо-часу = 12 с)")
    for left in range(14, 0, -2):
        print(f"  waiting for the break reminder... {left} s", flush=True)
        time.sleep(2)
    _, rem = call("GET", f"/api/reminders?patientId={pid}")
    for x in rem:
        print(f"  {x['kind']:<16} status={x['status']:<10} due={t(x['due_at'])[:8]}  created from event of {x['created_by']}")
    _, ack = call("POST", f"/api/reminders/{[x for x in rem if x['kind'] == 'Break'][0]['id']}/ack")
    print("  status:", ack["status"])


def part6(st):
    pid, sid = st["pid"], st["sid"]
    section("6. Завершення сесії і сповіщення (notification-service, async)")
    _, end = call("POST", f"/api/wear-sessions/{sid}/stop")
    show(end, ["status", "startedAt", "endedAt", "durationMin"])
    time.sleep(1.5)
    _, notes = call("GET", f"/api/notifications?patientId={pid}")
    for n in notes:
        print(f"  [{n['channel']}] {n['recipient'][:20]:<20} «{n['text']}»  ({n['delivered_by']})")


def part7(st):
    pid = st["pid"]
    section("7. Денний звіт (reporting-service: read-модель з подій RabbitMQ)")
    _, rep = call("GET", f"/api/reports/daily?patientId={pid}")
    show({k: v for k, v in rep.items() if k != "timeline"})
    print("\n  Events received by reporting-service from RabbitMQ:")
    for e in rep["timeline"]:
        print(f"  {t(e['at'])}  {e['type']:<28} from {e['source']}")
    print(f"\nPATIENT_ID={pid}")


PARTS = [part1, part2, part3, part4, part5, part6, part7]
state = json.loads(STATE.read_text()) if STATE.exists() and ARGS.part else {}
for i, fn in enumerate(PARTS, 1):
    if ARGS.part in (None, i):
        fn(state)
STATE.write_text(json.dumps(state))
