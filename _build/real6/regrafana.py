"""ЛР6: Grafana і n8n на абсолютних проміжках часу інцидентів (дані з Prometheus/Loki за час прогону)."""
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
SH = HERE / "shots"
LAB = Path("/Users/polinka/soa/lab6")
env = dict(l.split("=", 1) for l in (LAB / ".env").read_text().splitlines() if "=" in l and not l.startswith("#"))
KY = ZoneInfo("Europe/Kyiv")
day = datetime.fromtimestamp((HERE / "tid.txt").stat().st_mtime, KY)


def ms(hms):
    h, m, s = map(int, hms.split(":"))
    return int(day.replace(hour=h, minute=m, second=s).timestamp() * 1000)


ok_to = int((HERE / "tid.txt").stat().st_mtime * 1000)
G = "http://localhost:3000/d/prosthesis-soa?orgId=1&kiosk"
shots = [("grafana_ok.png", ok_to - 600_000, ok_to, "", 1650),
         ("grafana_latency.png", ms(sys.argv[1]) - 600_000, ms(sys.argv[1]), "", 1650),
         ("grafana_down.png", ms(sys.argv[2]) - 900_000, ms(sys.argv[2]), "", 1650),
         ("grafana_lag.png", ms(sys.argv[3]) - 900_000, ms(sys.argv[3]), "&viewPanel=panel-14", 700)]

with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = b.new_context(device_scale_factor=1.3, locale="en-US", timezone_id="Europe/Kyiv")
    pg = ctx.new_page()
    pg.goto("http://localhost:3000/login")
    pg.fill("input[name=user]", "admin")
    pg.fill("input[name=password]", env["GRAFANA_ADMIN_PASSWORD"])
    pg.keyboard.press("Enter")
    pg.wait_for_timeout(4000)
    print("after login:", pg.url, flush=True)
    for name, f, t, extra, h in shots:
        pg.set_viewport_size({"width": 1500, "height": h})
        pg.goto(f"{G}&from={f}&to={t}{extra}")
        try:
            pg.get_by_text("Healthy instances" if not extra else "outbox").first.wait_for(timeout=30000)
        except Exception:
            pass
        pg.wait_for_timeout(7000)
        pg.screenshot(path=str(SH / name))
        print("shot", name, flush=True)
    if len(sys.argv) > 4:
        b.close(); sys.exit()
    ctx2 = b.new_context(device_scale_factor=1.3, locale="en-US", viewport={"width": 1500, "height": 850})
    pg = ctx2.new_page()
    pg.goto("http://localhost:5678/signin")
    pg.fill("input[type=email]", env["N8N_OWNER_EMAIL"])
    pg.fill("input[type=password]", env["N8N_OWNER_PASSWORD"])
    pg.get_by_role("button", name="Sign in").click()
    pg.wait_for_timeout(5000)
    pg.goto("http://localhost:5678/workflow/incidentResponse01")
    try:
        pg.get_by_text("Alertmanager webhook").first.wait_for(timeout=60000)
    except Exception as e:
        print("n8n canvas:", e)
    pg.wait_for_timeout(4000)
    for btn in ("Close", "Dismiss"):
        try:
            pg.locator(".el-notification__closeBtn").first.click(timeout=2000)
        except Exception:
            pass
    pg.screenshot(path=str(SH / "n8n_workflow.png"))
    print("shot n8n_workflow.png")
    pg.goto("http://localhost:5678/workflow/incidentResponse01/executions")
    pg.wait_for_timeout(8000)
    pg.screenshot(path=str(SH / "n8n_executions.png"))
    print("shot n8n_executions.png")
    b.close()
