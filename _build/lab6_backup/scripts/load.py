#!/usr/bin/env python3
"""ЛР6: генератор навантаження через API Gateway (OAuth2 client credentials, лише stdlib).

  python3 scripts/load.py --seconds 120 --rps 15
"""
import argparse
import json
import random
import statistics
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

GW = "http://localhost:8080"
TOKEN_URL = "http://localhost:8180/realms/prosthesis/protocol/openid-connect/token"
lock = threading.Lock()
stats, lat = Counter(), []
token = {"v": None, "exp": 0}


def get_token():
    if time.time() < token["exp"] - 30:
        return token["v"]
    data = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": "load-generator",
                                   "client_secret": "load-test-secret"}).encode()   # тестовий клієнт стенда
    with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=data)) as r:
        t = json.load(r)
    token.update(v=t["access_token"], exp=time.time() + t["expires_in"])
    return token["v"]


def call(method, path, body=None, record=True):
    req = urllib.request.Request(GW + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"content-type": "application/json",
                                          "authorization": f"Bearer {get_token()}"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            st, out = r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        st, out = e.code, None
    except Exception:
        st, out = 599, None
    if record:
        with lock:
            stats[st] += 1
            lat.append(time.perf_counter() - t0)
    return st, out


def scenario(patients):
    pid = random.choice(patients)
    r = random.random()
    if r < 0.35:
        call("GET", f"/api/patients/{pid}")
    elif r < 0.55:
        call("GET", f"/api/wear-days/{time.strftime('%Y-%m-%d')}?patientId={pid}")
    elif r < 0.70:
        st, s = call("POST", "/api/wear-sessions", {"patientId": pid})
        if st == 409:   # вже є сесія – завершити активну
            st, a = call("GET", f"/api/wear-sessions/active?patientId={pid}")
            if st == 200 and a["status"] == "Active":
                call("POST", f"/api/wear-sessions/{a['id']}/stop")
    elif r < 0.88:
        call("POST", "/api/discomfort", {"patientId": pid, "score": random.choice([2, 3, 4, 5, 6, 8]),
                                         "type": random.choice(["pain", "pressure", "chafing"])})
    else:
        call("GET", f"/api/reports/daily?patientId={pid}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--rps", type=float, default=10)
    ap.add_argument("--patients", type=int, default=12)
    a = ap.parse_args()
    patients = []
    for i in range(a.patients):
        _, p = call("POST", "/api/patients", {"fullName": f"Навантажувальний пацієнт {i + 1}"}, record=False)
        call("PUT", f"/api/patients/{p['id']}/regimen", {"maxContinuousWearMin": 120, "breakDurationMin": 15,
                                                          "dailyTargetMin": 480}, record=False)
        patients.append(p["id"])
    print(f"Створено {len(patients)} пацієнтів; навантаження {a.rps} req/s протягом {a.seconds} с")
    t_end = time.time() + a.seconds
    with ThreadPoolExecutor(max_workers=16) as pool:
        while time.time() < t_end:
            pool.submit(scenario, patients)
            time.sleep(1 / a.rps)
    q = statistics.quantiles(lat, n=100)
    print(f"Запитів: {sum(stats.values())}; статуси: {dict(sorted(stats.items()))}")
    print(f"Латентність клієнта: p50={q[49] * 1000:.0f} мс  p95={q[94] * 1000:.0f} мс  p99={q[98] * 1000:.0f} мс")


if __name__ == "__main__":
    main()
