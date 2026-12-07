"""ЛР6: повний прогін для звіту – навантаження, інциденти, скріншоти."""
import json
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

SP = Path(__file__).parent
O = SP / "out6"
SH = O / "shots"
SH.mkdir(parents=True, exist_ok=True)
LAB = Path("/Users/polinka/soa/lab6")
TL = []          # хронологія


def now():
    return datetime.now().strftime("%H:%M:%S")


def mark(msg):
    TL.append(f"{now()}  {msg}")
    print(TL[-1], flush=True)


def get(url, data=None, headers=None, method=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"null")


def sh(*cmd):
    return subprocess.run(cmd, cwd=LAB, capture_output=True, text=True).stdout


def prom(q):
    return get("http://localhost:9090/api/v1/query?" + urllib.parse.urlencode({"query": q}))["data"]["result"]


def alerts():
    return {(a["labels"]["alertname"], a["labels"].get("container", "")): a["status"]["state"]
            for a in get("http://localhost:9093/api/v2/alerts")}


def tickets():
    return get("http://localhost:8099/tickets")


def wait(pred, timeout, step=3):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = pred()
        if r:
            return r
        time.sleep(step)
    return None


def shot(pg, url, name, wait_text=None, h=900, full=False, sleep=3):
    pg.set_viewport_size({"width": 1500, "height": h})
    pg.goto(url)
    if wait_text:
        try:
            pg.get_by_text(wait_text).first.wait_for(timeout=30000)
        except Exception:
            pass
    pg.wait_for_timeout(sleep * 1000)
    pg.screenshot(path=str(SH / name), full_page=full)


# ---------------------------------------------------------------- n8n owner (тестовий обліковий запис)
env = dict(l.split("=", 1) for l in (LAB / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
try:
    get("http://localhost:5678/rest/owner/setup", method="POST", headers={"content-type": "application/json"},
        data=json.dumps({"email": env["N8N_OWNER_EMAIL"], "firstName": "Lab", "lastName": "Six",
                         "password": env["N8N_OWNER_PASSWORD"]}).encode())
    mark("n8n: створено власника (тестовий обліковий запис)")
except Exception as e:
    mark(f"n8n owner setup: {e}")

# ---------------------------------------------------------------- навантаження
load = subprocess.Popen(["python3", "-I", "scripts/load.py", "--seconds", "780", "--rps", "10"], cwd=LAB,
                        stdout=open(O / "load.txt", "w"), stderr=subprocess.STDOUT)
mark("запущено генератор навантаження 10 req/s")
time.sleep(75)

# метрики/логи/трасування у звичайному режимі
(O / "metrics.txt").write_text(sh("docker", "compose", "exec", "-T", "gateway", "python", "-c",
                                  "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/metrics').read().decode())"))
rows = []
for q, lbl in [("0.50", "p50"), ("0.95", "p95"), ("0.99", "p99")]:
    for r in prom(f'histogram_quantile({q}, sum by (le, job) (rate(http_server_request_duration_seconds_bucket{{route!="unmatched"}}[1m])))'):
        rows.append((r["metric"]["job"], lbl, float(r["value"][1])))
thr = {r["metric"]["job"]: float(r["value"][1]) for r in prom('sum by (job) (rate(http_server_requests_total{route!="unmatched"}[1m]))')}
err = {r["metric"]["job"]: float(r["value"][1]) for r in prom('sum by (job) (rate(http_server_requests_total{status=~"5.."}[1m])) / sum by (job) (rate(http_server_requests_total[1m]))')}
dist = [(r["metric"]["container"], float(r["value"][1])) for r in prom('sum by (container) (rate(http_server_requests_total{job="wear-tracking-service"}[2m]))')]
lag = [(r["metric"]["job"], float(r["value"][1])) for r in prom('histogram_quantile(0.95, sum by (le, job) (rate(outbox_publish_lag_seconds_bucket[2m])))')]
(O / "promql.json").write_text(json.dumps({"lat": rows, "thr": thr, "err": err, "dist": dist, "lag": lag}, ensure_ascii=False))
logs = sh("docker", "compose", "logs", "--no-log-prefix", "--since", "20s", "wear-tracking-service")
(O / "jsonlogs.txt").write_text("\n".join([l for l in logs.splitlines() if l.startswith("{") and "trace_id" in l][:6]))

# трасування: знайти трасу POST /api/wear-sessions з найбільшою кількістю спанів
traces = get("http://localhost:16686/api/traces?" + urllib.parse.urlencode(
    {"service": "edge-gateway", "limit": 60, "lookback": "5m", "operation": "POST /api/{path:path}"}))["data"]
best = max(traces, key=lambda t: (len({p['serviceName'] for p in t['processes'].values()}), len(t["spans"])))
tid = best["traceID"]
(O / "trace.json").write_text(json.dumps({"traceID": tid, "spans": len(best["spans"]),
                                          "services": sorted({p["serviceName"] for p in best["processes"].values()}),
                                          "ops": [s["operationName"] for s in best["spans"]]}, ensure_ascii=False))
loki = get("http://localhost:3100/loki/api/v1/query_range?" + urllib.parse.urlencode(
    {"query": '{compose_service=~".+"} |= "%s"' % tid, "limit": 30, "start": str(int((time.time() - 600) * 1e9))}))
lines = sorted((v for s in loki["data"]["result"] for v in s["values"]), key=lambda v: v[0])
(O / "loki_trace.txt").write_text("\n".join(v[1] for v in lines))
mark(f"traceID={tid[:16]}… спанів={len(best['spans'])}")

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(device_scale_factor=1.3, locale="uk-UA", timezone_id="Europe/Kyiv")
    pg = ctx.new_page()
    shot(pg, "http://localhost:3000/d/prosthesis-soa?orgId=1&refresh=5s&from=now-10m&to=now&kiosk", "grafana_ok.png",
         "Healthy instances", h=1650, sleep=6)
    shot(pg, f"http://localhost:16686/trace/{tid}", "jaeger_trace.png", "edge-gateway", h=1000, sleep=4)

    # ------------------------------------------------------------ сценарій 1: деградація латентності
    mark("СЦЕНАРІЙ 1: chaos delay 900 мс на wear-tracking-service-2")
    (O / "chaos.txt").write_text(sh("python3", "-I", "scripts/chaos.py", "wear-tracking-service", "2", "--delay", "900"))
    c2 = json.loads((O / "chaos.txt").read_text().split("-> ", 1)[1])["instance"]
    st = wait(lambda: alerts().get(("HighLatencyP99", c2)) == "active", 240)
    mark(f"Alertmanager: HighLatencyP99 ({c2}) firing" if st else "HighLatencyP99 не спрацював")
    shot(pg, "http://localhost:9090/alerts", "prom_alerts.png", "HighLatencyP99", h=900)
    t = wait(lambda: [x for x in tickets() if "p99" in x["title"] and x["remediation"]], 240)
    if t:
        mark(f"n8n: тікет {t[0]['key']} створено, AI-тріаж отримано, авто-відкат виконано")
    shot(pg, "http://localhost:3000/d/prosthesis-soa?orgId=1&from=now-10m&to=now&kiosk", "grafana_latency.png",
         "Healthy instances", h=1650, sleep=6)
    t = wait(lambda: [x for x in tickets() if "p99" in x["title"] and x["status"] == "Resolved"], 240)
    mark(f"алерт resolved -> тікет {t[0]['key']} закрито" if t else "тікет latency не закрито")

    # ------------------------------------------------------------ сценарій 2: падіння інстансу
    mark("СЦЕНАРІЙ 2: docker pause prosthesis-wear-tracking-service-3 (node down)")
    sh("docker", "pause", "prosthesis-wear-tracking-service-3")
    st = wait(lambda: [k for k, v in alerts().items() if k[0] == "InstanceDown" and v == "active"], 120)
    mark(f"Alertmanager: InstanceDown {st[0][1]} firing" if st else "InstanceDown не спрацював")
    shot(pg, "http://localhost:3000/d/prosthesis-soa?orgId=1&from=now-15m&to=now&kiosk", "grafana_down.png",
         "Healthy instances", h=1650, sleep=6)
    t = wait(lambda: [x for x in tickets() if x["title"].startswith("Інстанс") and x["status"] == "Open"], 180)
    if t:
        mark(f"n8n: тікет {t[0]['key']} [critical] створено")
    sh("docker", "unpause", "prosthesis-wear-tracking-service-3")
    mark("docker unpause – інстанс відновлено")
    t = wait(lambda: [x for x in tickets() if x["title"].startswith("Інстанс") and x["status"] == "Resolved"], 180)
    mark(f"алерт resolved -> тікет {t[0]['key']} закрито" if t else "тікет InstanceDown не закрито")

    # ------------------------------------------------------------ сценарій 3: replication lag
    mark("СЦЕНАРІЙ 3: docker compose stop rabbitmq (події накопичуються в outbox)")
    sh("docker", "compose", "stop", "rabbitmq")
    st = wait(lambda: [k for k, v in alerts().items() if k[0] == "ReplicationLag" and v == "active"], 150)
    mark(f"Alertmanager: ReplicationLag firing ({len(st)} інстанс(и))" if st else "ReplicationLag не спрацював")
    lagv = prom("max by (job) (outbox_oldest_pending_seconds)")
    (O / "lag_now.json").write_text(json.dumps([(r["metric"]["job"], r["value"][1]) for r in lagv]))
    shot(pg, "http://localhost:3000/d/prosthesis-soa?orgId=1&from=now-15m&to=now&kiosk&viewPanel=13", "grafana_lag.png",
         None, h=700, sleep=6)
    t = wait(lambda: [x for x in tickets() if "Outbox" in x["title"]], 180)
    if t:
        mark(f"n8n: тікет {t[0]['key']} (ReplicationLag) створено")
    sh("docker", "compose", "start", "rabbitmq")
    mark("docker compose start rabbitmq")
    t = wait(lambda: [x for x in tickets() if "Outbox" in x["title"]] and
             all(x["status"] == "Resolved" for x in tickets() if "Outbox" in x["title"]), 240)
    mark("усі тікети ReplicationLag закрито" if t else "тікети lag ще відкриті")

    # ------------------------------------------------------------ підсумкові скріншоти
    shot(pg, "http://localhost:8099/", "tickets.png", "Інциденти", h=700, full=True)
    shot(pg, "http://localhost:3000/d/prosthesis-soa?orgId=1&from=now-20m&to=now&kiosk", "grafana_final.png",
         "Healthy instances", h=1650, sleep=6)
    shot(pg, "http://localhost:9093/#/alerts", "alertmanager.png", None, h=700)
    # n8n
    pg.set_viewport_size({"width": 1500, "height": 850})
    pg.goto("http://localhost:5678/signin")
    try:
        pg.fill("input[type=email]", env["N8N_OWNER_EMAIL"])
        pg.fill("input[type=password]", env["N8N_OWNER_PASSWORD"])
        pg.get_by_role("button", name="Sign in").click()
        pg.wait_for_timeout(4000)
        shot(pg, "http://localhost:5678/workflow/incidentResponse01", "n8n_workflow.png", None, h=850, sleep=5)
        shot(pg, "http://localhost:5678/workflow/incidentResponse01/executions", "n8n_executions.png", None, h=850, sleep=5)
    except Exception as e:
        mark(f"n8n UI: {e}")
    b.close()

load.wait(timeout=900)
(O / "timeline.txt").write_text("\n".join(TL))
(O / "tickets.json").write_text(json.dumps(tickets(), ensure_ascii=False, indent=1))
mark("DONE")
