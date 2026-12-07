#!/usr/bin/env python3
"""ЛР5: перевірка безпеки API (лише стандартна бібліотека).

  python3 scripts/auth_demo.py <clinician_token> <patient_token> [sid csrf]
Токени отримуються входом у браузері: http://localhost:8080/auth/login?client=clinician-portal
та ?client=patient-app (DEV-режим показує access_token на сторінці після входу).
"""
import base64
import json
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

GW = "http://localhost:8080"
KC = "http://localhost:8180/realms/prosthesis/protocol/openid-connect/token"
ROOT = Path(__file__).resolve().parent.parent
CLIN, PAT = sys.argv[1], sys.argv[2]
SID, CSRF = (sys.argv[3], sys.argv[4]) if len(sys.argv) > 4 else (None, None)


def call(method, path, token=None, body=None, headers=None, base=GW, raw=None):
    h = {"content-type": "application/json", **(headers or {})}
    if token:
        h["authorization"] = f"Bearer {token}"
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + urllib.parse.quote(path, safe="/?=&:%"), data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def show(label, st, hdr, body, keys=("www-authenticate", "retry-after")):
    extra = "  ".join(f"{k}: {hdr[k]}" for k in keys if k in hdr)
    try:
        b = json.loads(body)
        b = json.dumps(b, ensure_ascii=False)
    except Exception:
        b = body.decode()[:80]
    print(f"  {label:<46} -> HTTP {st}  {b[:110]}" + (f"\n  {'':<46}    {extra}" if extra else ""))


def claims(tok):
    p = tok.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))


def section(t):
    print(f"\n=== {t}")


for name, tok in (("clinician-portal (dr.petrenko)", CLIN), ("patient-app (ivanenko)", PAT)):
    c = claims(tok)
    print(f"{name}: sub={c['sub'][:8]}… azp={c['azp']} aud={c['aud']} exp={c['exp']}\n   scope={c['scope']}")

section("1. Запит без токена / з підробленим токеном")
show("GET /api/patients (без токена)", *call("GET", "/api/patients?name=Іван"))
h, p, s = CLIN.split(".")
fake = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
fake["scope"] += " admin"
forged = h + "." + base64.urlsafe_b64encode(json.dumps(fake).encode()).rstrip(b"=").decode() + "." + s
show("GET /api/patients (змінений payload, старий підпис)", *call("GET", "/api/patients?name=Іван", forged))
none_alg = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode() + "." + p + "."
show("GET /api/patients (alg=none)", *call("GET", "/api/patients?name=Іван", none_alg))

section("2. Портал лікаря: усі scopes клініциста")
st, _, b = call("POST", "/api/patients", CLIN, {"fullName": "Пацієнт ЛР5"})
show("POST /api/patients (profile.write)", st, _, b)
pid = json.loads(b)["id"]
show("PUT  /api/patients/{id}/regimen (profile.write)", *call("PUT", f"/api/patients/{pid}/regimen", CLIN,
     {"maxContinuousWearMin": 120, "breakDurationMin": 15, "dailyTargetMin": 480}))
show("GET  /api/reports/daily (reports.read)", *call("GET", f"/api/reports/daily?patientId={pid}", CLIN))

section("3. Застосунок пацієнта: обмежені scopes (least privilege)")
show("GET  /api/patients/{id} (profile.read)", *call("GET", f"/api/patients/{pid}", PAT))
show("PUT  /api/patients/{id}/regimen (немає profile.write)", *call("PUT", f"/api/patients/{pid}/regimen", PAT,
     {"maxContinuousWearMin": 600, "breakDurationMin": 5, "dailyTargetMin": 900}))
show("GET  /api/reports/daily (немає reports.read)", *call("GET", f"/api/reports/daily?patientId={pid}", PAT))
show("POST /api/wear-sessions (wear.write, token relay)", *call("POST", "/api/wear-sessions", PAT, {"patientId": pid}))
show("POST /api/discomfort (discomfort.write)", *call("POST", "/api/discomfort", PAT,
     {"patientId": pid, "score": 4, "type": "pressure"}))

section("4. Zero Trust: прямий виклик сервісу в обхід gateway")
code = ("import urllib.request,sys\nreq=urllib.request.Request('http://wear-tracking-service:8000/wear-sessions/active"
        f"?patientId={pid}', headers={{'authorization': sys.argv[1]}} if sys.argv[1] else {{}})\n"
        "try:\n r=urllib.request.urlopen(req); print(r.status, r.read()[:80].decode())\n"
        "except urllib.error.HTTPError as e: print(e.code, e.read()[:120].decode())")
for lbl, tok in (("без токена", ""), ("з токеном пацієнта", f"Bearer {PAT}")):
    out = subprocess.run(["docker", "compose", "exec", "-T", "gateway", "python", "-c", code, tok],
                         cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(f"  {'wear-tracking-service:8000 ' + lbl:<46} -> HTTP {out[:140]}")

section("5. Client Credentials: сервісний акаунт AI-агентів (ЛР4)")
form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": "prosthesis-agents",
                               "client_secret": "agents-test-secret"}).encode()
st, _, b = call("POST", "", raw=form, base=KC, headers={"content-type": "application/x-www-form-urlencoded"})
agent = json.loads(b)["access_token"]
print(f"  token endpoint -> HTTP {st}; scope={claims(agent)['scope']}")
show("GET  /api/patients/{id} (агент)", *call("GET", f"/api/patients/{pid}", agent))
show("PUT  /api/patients/{id}/regimen (агент)", *call("PUT", f"/api/patients/{pid}/regimen", agent,
     {"maxContinuousWearMin": 90, "breakDurationMin": 10, "dailyTargetMin": 400}))

section("6. Rate limiting: 40 запитів поспіль від одного користувача")
codes = {}
for _ in range(40):
    st, hdr, _ = call("GET", f"/api/patients/{pid}", PAT)
    codes[st] = codes.get(st, 0) + 1
    if st == 429:
        last = hdr
print(f"  статуси: {codes};  Retry-After: {last.get('retry-after')} с")

section("7. CORS: preflight від сайту кафедри і від стороннього сайту")
for origin in ("https://cad.kpi.ua", "https://evil.example"):
    st, hdr, _ = call("OPTIONS", "/api/patients?name=x", headers={
        "Origin": origin, "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type"})
    print(f"  OPTIONS Origin: {origin:<20} -> HTTP {st}  ACAO={hdr.get('access-control-allow-origin')}  "
          f"methods={hdr.get('access-control-allow-methods')}  credentials={hdr.get('access-control-allow-credentials')}")
st, hdr, _ = call("GET", f"/api/patients/{pid}", CLIN, headers={"Origin": "https://cad.kpi.ua"})
print(f"  GET Origin: https://cad.kpi.ua -> HTTP {st}  ACAO={hdr.get('access-control-allow-origin')}  "
      f"expose={hdr.get('access-control-expose-headers')}  X-Served-By={hdr.get('x-served-by')}")

if SID:
    section("8. CSRF: сесія BFF (cookie) – змінюючий запит без і з X-CSRF-Token")
    ck = {"Cookie": f"sid={SID}; csrf_token={CSRF}"}
    show("POST /api/discomfort (cookie, без токена CSRF)", *call("POST", "/api/discomfort", headers=ck,
         body={"patientId": pid, "score": 3}))
    show("POST /api/discomfort (cookie + X-CSRF-Token)", *call("POST", "/api/discomfort",
         headers={**ck, "X-CSRF-Token": CSRF}, body={"patientId": pid, "score": 3}))
