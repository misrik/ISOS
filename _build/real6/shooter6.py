"""ЛР6: браузерні скріншоти Grafana / Jaeger / Prometheus / тікетів / n8n у потрібні моменти.
  shooter6.py ok        – нормальний режим: Grafana + найкраща траса в Jaeger (traceID -> tid.txt)
  shooter6.py incidents – чекає на алерти під час incident_drill.py і знімає дашборди
  shooter6.py final     – тікети і n8n (тестовий власник n8n з .env стенда)"""
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
SH = HERE / "shots"
SH.mkdir(exist_ok=True)
LAB = Path("/Users/polinka/soa/lab6")
G = "http://localhost:3000/d/prosthesis-soa?orgId=1&kiosk"


def get(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.loads(r.read() or b"null")


def active(name):
    return [a for a in get("http://localhost:9093/api/v2/alerts")
            if a["labels"]["alertname"] == name and a["status"]["state"] == "active"]


def wait(pred, timeout, step=3):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(step)
    return False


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
    print("shot", name, flush=True)


mode = sys.argv[1]
with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(device_scale_factor=1.3, locale="en-US", timezone_id="Europe/Kyiv")
    pg = ctx.new_page()
    env = dict(l.split("=", 1) for l in (LAB / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
    pg.goto("http://localhost:3000/login")
    pg.fill("input[name=user]", "admin")
    pg.fill("input[name=password]", env["GRAFANA_ADMIN_PASSWORD"])
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(4000)
    if mode == "ok":
        traces = get("http://localhost:16686/api/traces?" + urllib.parse.urlencode(
            {"service": "edge-gateway", "limit": 60, "lookback": "5m", "operation": "POST /api/{path:path}"}))["data"]
        best = max(traces, key=lambda t: (len({x["serviceName"] for x in t["processes"].values()}), len(t["spans"])))
        (HERE / "tid.txt").write_text(best["traceID"])
        shot(pg, G + "&refresh=5s&from=now-10m&to=now", "grafana_ok.png", "Healthy instances", h=1650, sleep=6)
        shot(pg, f"http://localhost:16686/trace/{best['traceID']}", "jaeger_trace.png", "edge-gateway", h=1000, sleep=4)
    elif mode == "incidents":
        if wait(lambda: active("HighLatencyP99"), 300):
            time.sleep(10)
            shot(pg, "http://localhost:9090/alerts", "prom_alerts.png", "HighLatencyP99", h=900)
            shot(pg, G + "&from=now-10m&to=now", "grafana_latency.png", "Healthy instances", h=1650, sleep=6)
        if wait(lambda: active("InstanceDown"), 1500):
            time.sleep(5)
            shot(pg, G + "&from=now-15m&to=now", "grafana_down.png", "Healthy instances", h=1650, sleep=6)
        if wait(lambda: active("ReplicationLag"), 1500):
            time.sleep(5)
            shot(pg, G + "&from=now-15m&to=now&viewPanel=panel-14", "grafana_lag.png", None, h=700, sleep=6)
    elif mode == "final":
        env = dict(l.split("=", 1) for l in (LAB / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
        shot(pg, "http://localhost:8099/", "tickets.png", "Incidents", h=700, full=True)
        pg.set_viewport_size({"width": 1500, "height": 850})
        pg.goto("http://localhost:5678/signin")
        pg.fill("input[type=email]", env["N8N_OWNER_EMAIL"])
        pg.fill("input[type=password]", env["N8N_OWNER_PASSWORD"])
        pg.get_by_role("button", name="Sign in").click()
        pg.wait_for_timeout(4000)
        pg.goto("http://localhost:5678/workflow/incidentResponse01")
        try:
            pg.get_by_text("Alertmanager webhook").first.wait_for(timeout=60000)
        except Exception:
            pass
        pg.wait_for_timeout(4000)
        pg.screenshot(path=str(SH / "n8n_workflow.png"))
        shot(pg, "http://localhost:5678/workflow/incidentResponse01/executions", "n8n_executions.png", None, h=850, sleep=5)
    b.close()
