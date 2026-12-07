"""ЛР5: вхід у браузері (Authorization Code + PKCE) з тестовими обліковими даними локального стенда
(значення з infra/keycloak/gen_realms.py), скріншоти Keycloak і сторінки профілю, збереження токенів."""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1])
SH = OUT / "shots"
SH.mkdir(parents=True, exist_ok=True)
APP = "http://localhost:8080"
res = {}


def kc_login(page, user, pwd, shot=None):
    page.wait_for_selector("#username")
    if shot:
        page.screenshot(path=str(SH / shot))
    page.fill("#username", user)
    page.fill("#password", pwd)
    page.click("#kc-login")


def ctx_new(b):
    return b.new_context(viewport={"width": 1200, "height": 760}, device_scale_factor=1.5, locale="en-US")


with sync_playwright() as p:
    b = p.chromium.launch(channel="chrome", headless=True)
    ctx = ctx_new(b)
    pg = ctx.new_page()
    pg.goto(f"{APP}/auth/login?client=clinician-portal")
    kc_login(pg, "dr.petrenko", "Clinician#2026", "kc_login.png")
    pg.wait_for_selector("#token")
    pg.screenshot(path=str(SH / "profile_clinician.png"), full_page=True)
    res["clinician"] = pg.input_value("#token")
    ck = {c["name"]: c["value"] for c in ctx.cookies()}
    res["sid"], res["csrf"] = ck.get("sid"), ck.get("csrf_token")
    ctx.close()

    ctx = ctx_new(b)
    pg = ctx.new_page()
    pg.goto(f"{APP}/auth/login?client=patient-app")
    kc_login(pg, "ivanenko", "Patient#2026x")
    pg.wait_for_selector("#token")
    pg.screenshot(path=str(SH / "profile_patient.png"), full_page=True)
    res["patient"] = pg.input_value("#token")
    ctx.close()

    ctx = ctx_new(b)
    pg = ctx.new_page()
    pg.goto(f"{APP}/auth/login?client=patient-app")
    pg.wait_for_selector("#social-kpi-sso")
    pg.click("#social-kpi-sso")
    kc_login(pg, "student.kpi", "Student#2026", "kc_kpi_sso.png")
    pg.wait_for_load_state()
    for _ in range(3):
        if pg.locator("#token").count():
            break
        if pg.locator("input[type=submit], button[type=submit]").count():
            pg.locator("input[type=submit], button[type=submit]").first.click()
            pg.wait_for_load_state()
    pg.wait_for_selector("#token")
    pg.screenshot(path=str(SH / "profile_brokered.png"), full_page=True)
    res["brokered"] = pg.input_value("#token")
    ctx.close()
    b.close()

(OUT / "tokens.json").write_text(json.dumps(res, indent=2))
(OUT / "tokens.env").write_text(f"export CLINICIAN_TOKEN={res['clinician']}\nexport PATIENT_TOKEN={res['patient']}\n"
                                f"export SID={res['sid']}\nexport CSRF={res['csrf']}\n")
print("ok")
