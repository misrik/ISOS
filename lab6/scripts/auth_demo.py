#!/usr/bin/env python3
import base64
import json
import time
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


SEL = set()
for part in (sys.argv[5] if len(sys.argv) > 5 else "1-8").split(","):
    lo, _, hi = part.partition("-")
    SEL.update(range(int(lo), int(hi or lo) + 1))
CUR = 1
_print = print


def print(*a, **k):
    """Output only for the selected parts (argv[5], e.g. 1-4); the steps themselves always run."""
    if CUR in SEL:
        _print(*a, **k)


def section(n):
    global CUR
    CUR = n
    print()


for name, tok in (("clinician-portal (dr.petrenko)", CLIN), ("patient-app (ivanenko)", PAT)):
    c = claims(tok)
    print(f"{name}: sub={c['sub'][:8]}… azp={c['azp']} aud={c['aud']} exp={c['exp']}\n   scope={c['scope']}")

section(1)
show("GET /api/patients (no token)", *call("GET", "/api/patients?name=Ivan"))
h, p, s = CLIN.split(".")
fake = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
fake["scope"] += " admin"
forged = h + "." + base64.urlsafe_b64encode(json.dumps(fake).encode()).rstrip(b"=").decode() + "." + s
show("GET /api/patients (edited payload, old signature)", *call("GET", "/api/patients?name=Ivan", forged))
none_alg = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode() + "." + p + "."
show("GET /api/patients (alg=none)", *call("GET", "/api/patients?name=Ivan", none_alg))

section(2)
pid = claims(PAT)["sub"]                     # patient record id = Keycloak user id of the patient account
show("POST /api/patients (profile.write, accountId)", *call("POST", "/api/patients", CLIN,
     {"fullName": "Ivanenko Oleh", "accountId": pid}))
st, _, b = call("POST", "/api/patients", CLIN, {"fullName": "Other Patient LR5"})
show("POST /api/patients (another patient)", st, _, b)
other = json.loads(b)["id"]
show("PUT  /api/patients/{id}/regimen (profile.write)", *call("PUT", f"/api/patients/{pid}/regimen", CLIN,
     {"maxContinuousWearMin": 120, "breakDurationMin": 15, "dailyTargetMin": 480}))
show("GET  /api/reports/daily (reports.read)", *call("GET", f"/api/reports/daily?patientId={pid}", CLIN))

section(3)
show("GET  /api/patients/{id} (own record)", *call("GET", f"/api/patients/{pid}", PAT))
show("GET  /api/patients/{other} (another patient)", *call("GET", f"/api/patients/{other}", PAT))
show("GET  /api/discomfort?patientId={other}", *call("GET", f"/api/discomfort?patientId={other}", PAT))
show("POST /api/discomfort for {other}", *call("POST", "/api/discomfort", PAT, {"patientId": other, "score": 9}))
st, _, b = call("GET", "/api/patients?name=", PAT)
print(f"  {'GET  /api/patients?name= (search all)':<46} -> HTTP {st}  found: {len(json.loads(b))} (only own record)")
show("PUT  /api/patients/{id}/regimen (no profile.write)", *call("PUT", f"/api/patients/{pid}/regimen", PAT,
     {"maxContinuousWearMin": 600, "breakDurationMin": 5, "dailyTargetMin": 900}))
show("GET  /api/reports/daily (no reports.read)", *call("GET", f"/api/reports/daily?patientId={pid}", PAT))
show("POST /api/wear-sessions (wear.write, token relay)", *call("POST", "/api/wear-sessions", PAT, {"patientId": pid}))
show("POST /api/discomfort (discomfort.write)", *call("POST", "/api/discomfort", PAT,
     {"patientId": pid, "score": 4, "type": "pressure"}))

section(4)
code = ("import urllib.request,sys\nreq=urllib.request.Request('http://wear-tracking-service:8000/wear-sessions/active"
        f"?patientId={pid}', headers={{'authorization': sys.argv[1]}} if sys.argv[1] else {{}})\n"
        "try:\n r=urllib.request.urlopen(req); print(r.status, r.read()[:80].decode())\n"
        "except urllib.error.HTTPError as e: print(e.code, e.read()[:120].decode())")
for lbl, tok in (("without token", ""), ("with patient token", f"Bearer {PAT}")):
    out = subprocess.run(["docker", "compose", "exec", "-T", "gateway", "python", "-c", code, tok],
                         cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(f"  {'wear-tracking-service:8000 ' + lbl:<46} -> HTTP {out[:140]}")

section(5)
form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": "prosthesis-agents",
                               "client_secret": "agents-test-secret"}).encode()
st, _, b = call("POST", "", raw=form, base=KC, headers={"content-type": "application/x-www-form-urlencoded"})
agent = json.loads(b)["access_token"]
print(f"  token endpoint -> HTTP {st}; scope={claims(agent)['scope']}")
show("GET  /api/patients/{id} (agent)", *call("GET", f"/api/patients/{pid}", agent))
show("PUT  /api/patients/{id}/regimen (agent)", *call("PUT", f"/api/patients/{pid}/regimen", agent,
     {"maxContinuousWearMin": 90, "breakDurationMin": 10, "dailyTargetMin": 400}))

section(6)
codes, last = {}, {}
N = 420                                   # ЛР6: ліміт на клієнта 400 запитів / 10 с (під генератор навантаження)
for _ in range(N):
    st, hdr, _ = call("GET", f"/api/patients/{pid}", PAT)
    codes[st] = codes.get(st, 0) + 1
    if st == 429:
        last = hdr
print(f"  {N} requests in a row, statuses: {codes};  Retry-After: {last.get('retry-after', '-')} s")
time.sleep(11)                            # let the 10 s window pass before the next checks

section(7)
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
    section(8)
    ck = {"Cookie": f"sid={SID}; csrf_token={CSRF}"}
    show("POST /api/discomfort (cookie, no CSRF token)", *call("POST", "/api/discomfort", headers=ck,
         body={"patientId": pid, "score": 3}))
    show("POST /api/discomfort (cookie + X-CSRF-Token)", *call("POST", "/api/discomfort",
         headers={**ck, "X-CSRF-Token": CSRF}, body={"patientId": pid, "score": 3}))
