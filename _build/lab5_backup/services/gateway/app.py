"""Edge service / API Gateway (ЛР2) + безпека (ЛР5).

ЛР5:
  * CORS          – дозволено origin https://cad.kpi.ua (CORSMiddleware; gateway не перезаписує CORS-заголовки)
  * OAuth2/OIDC   – вхід через Keycloak за Authorization Code Grant + PKCE (gateway як BFF):
                    /auth/login -> Keycloak -> /auth/callback -> сесія (HttpOnly cookie) ; /auth/logout
  * JWT           – кожен /api/** запит: Bearer-токен (або сесія BFF) -> перевірка підпису/exp/iss/aud,
                    OAuth scope для маршруту (403 insufficient_scope); токен передається сервісам (token relay)
  * CSRF          – для cookie-сесій змінюючі запити вимагають заголовок X-CSRF-Token (double submit)
  * Rate limiting – обмеження кількості запитів на суб'єкта (429 + Retry-After)
"""
import base64
import hashlib
import html
import json
import os
import secrets
import time
import urllib.parse
import uuid

import httpx
import jwt
from fastapi import HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from common.security import (AUTH_MODE, ISSUER, RateLimiter, authorize, current_authorization)
from common.svc import INSTANCE, SERVICE_NAME, WHO, create_app, log, now

app, svc = create_app("edge-gateway", use_db=False, use_bus=False)

# ------------------------------------------------------------------ налаштування
CORS_ORIGINS = [o for o in os.getenv("CORS_ORIGINS", "https://cad.kpi.ua").split(",") if o]
APP_URL = os.getenv("APP_URL", "http://localhost:8080")
KC_PUBLIC = os.getenv("KEYCLOAK_PUBLIC_URL", "http://localhost:8180")
KC_INTERNAL = os.getenv("KEYCLOAK_INTERNAL_URL", "http://keycloak:8080")
REALM = os.getenv("KEYCLOAK_REALM", "prosthesis")
DEV_SHOW_TOKEN = os.getenv("DEV_SHOW_TOKEN", "false") == "true"     # лише навчальний стенд
limiter = RateLimiter(int(os.getenv("RATE_LIMIT_REQUESTS", "30")), float(os.getenv("RATE_LIMIT_WINDOW_S", "10")))

CLIENT_SCOPES = {   # які scopes запитує кожен клієнт (least privilege)
    "clinician-portal": "openid profile.read profile.write wear.read wear.write discomfort.read "
                        "discomfort.write reminders.read reports.read",
    "patient-app": "openid profile.read wear.read wear.write discomfort.read discomfort.write reminders.read",
}

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Request-Id"],
    expose_headers=["X-Request-Id", "X-Served-By", "X-Gateway", "Retry-After"],
    max_age=600,
)

ROUTES = [
    ("/api/patients", "patient-profile-service", "/patients"),
    ("/api/wear-sessions", "wear-tracking-service", "/wear-sessions"),
    ("/api/wear-days", "wear-tracking-service", "/wear-days"),
    ("/api/discomfort", "discomfort-service", "/discomfort"),
    ("/api/reminders", "reminder-service", "/reminders"),
    ("/api/notifications", "notification-service", "/notifications"),
    ("/api/reports", "reporting-service", "/reports"),
    ("/api/chain", "discomfort-service", "/chain"),
]
SERVICES = sorted({r[1] for r in ROUTES})

# Серверні сесії BFF: токени не потрапляють у браузер, у cookie лише випадковий id
SESSIONS: dict[str, dict] = {}
PENDING: dict[str, dict] = {}       # state -> {verifier, nonce, client, created}


def _err(e: HTTPException) -> JSONResponse:
    return JSONResponse(e.detail if isinstance(e.detail, dict) else {"detail": e.detail},
                        status_code=e.status_code, headers=e.headers)


# ------------------------------------------------------------------ OAuth2 Authorization Code + PKCE
@app.get("/auth/login")
async def login(client: str = "clinician-portal", idp: str | None = None):
    if client not in CLIENT_SCOPES:
        raise HTTPException(400, "unknown client")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    PENDING[state] = {"verifier": verifier, "nonce": nonce, "client": client, "created": time.time()}
    params = {"client_id": client, "response_type": "code", "scope": CLIENT_SCOPES[client],
              "redirect_uri": f"{APP_URL}/auth/callback", "state": state, "nonce": nonce,
              "code_challenge": challenge, "code_challenge_method": "S256"}
    if idp:
        params["kc_idp_hint"] = idp      # одразу перейти до зовнішнього IdP
    url = f"{KC_PUBLIC}/realms/{REALM}/protocol/openid-connect/auth?" + urllib.parse.urlencode(params)
    log.info("AUTH: login client=%s -> redirect to Keycloak (PKCE S256)", client)
    return RedirectResponse(url, status_code=302)


@app.get("/auth/callback")
async def callback(code: str = "", state: str = "", error: str = ""):
    p = PENDING.pop(state, None)
    if error or not p or time.time() - p["created"] > 300:
        raise HTTPException(400, f"invalid OAuth state or error: {error}")
    async with httpx.AsyncClient(timeout=10) as h:
        r = await h.post(f"{KC_INTERNAL}/realms/{REALM}/protocol/openid-connect/token", data={
            "grant_type": "authorization_code", "code": code, "client_id": p["client"],
            "redirect_uri": f"{APP_URL}/auth/callback", "code_verifier": p["verifier"]})
    if r.status_code != 200:
        raise HTTPException(400, f"token exchange failed: {r.text[:200]}")
    tokens = r.json()
    claims = authorize("GET", "/chain", f"Bearer {tokens['access_token']}")    # повна перевірка JWT
    idt = jwt.decode(tokens["id_token"], options={"verify_signature": False})
    if idt.get("nonce") != p["nonce"]:
        raise HTTPException(400, "nonce mismatch")
    sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
    SESSIONS[sid] = {"access_token": tokens["access_token"], "refresh_token": tokens.get("refresh_token"),
                     "claims": claims, "client": p["client"], "csrf": csrf}
    log.info("AUTH: callback ok user=%s client=%s scopes=%s idp=%s", claims.get("preferred_username"),
             p["client"], claims.get("scope"), idt.get("identity_provider", "-"))
    resp = HTMLResponse(_profile_page(claims, p["client"], idt, tokens["access_token"]))
    resp.set_cookie("sid", sid, httponly=True, samesite="lax", secure=APP_URL.startswith("https"), max_age=1800)
    resp.set_cookie("csrf_token", csrf, httponly=False, samesite="strict", max_age=1800)
    return resp


@app.get("/auth/me")
async def me(request: Request):
    s = SESSIONS.get(request.cookies.get("sid", ""))
    if not s:
        return JSONResponse({"authenticated": False}, status_code=401)
    c = s["claims"]
    return {"authenticated": True, "user": c.get("preferred_username"), "client": s["client"],
            "scopes": c.get("scope", "").split(), "roles": c.get("realm_access", {}).get("roles", [])}


@app.get("/auth/logout")
async def logout(request: Request):
    SESSIONS.pop(request.cookies.get("sid", ""), None)
    resp = RedirectResponse(f"{KC_PUBLIC}/realms/{REALM}/protocol/openid-connect/logout?"
                            + urllib.parse.urlencode({"post_logout_redirect_uri": f"{APP_URL}/auth/me",
                                                      "client_id": "clinician-portal"}))
    resp.delete_cookie("sid")
    resp.delete_cookie("csrf_token")
    return resp


def _profile_page(c: dict, client: str, idt: dict, token: str) -> str:
    rows = [("Користувач", c.get("preferred_username")), ("ПІБ", c.get("name")), ("Клієнт OAuth", client),
            ("Ролі", ", ".join(r for r in c.get("realm_access", {}).get("roles", []) if r in ("clinician", "patient"))),
            ("Scopes", c.get("scope")), ("Audience", c.get("aud")), ("Issuer", c.get("iss")),
            ("Identity provider", idt.get("identity_provider", "локальний обліковий запис")),
            ("Токен дійсний до", time.strftime("%H:%M:%S", time.localtime(c["exp"])))]
    tr = "".join(f"<tr><th>{html.escape(k)}</th><td>{html.escape(str(v))}</td></tr>" for k, v in rows)
    tok = (f"<p>access_token (лише DEV-режим):</p><textarea id='token' rows='4' cols='90' readonly>"
           f"{html.escape(token)}</textarea>") if DEV_SHOW_TOKEN else ""
    return (f"<!doctype html><html lang='uk'><meta charset='utf-8'><title>Вхід виконано</title>"
            f"<body style='font-family:sans-serif;max-width:820px;margin:32px auto'>"
            f"<h2>✅ Вхід виконано (OAuth 2.0 Authorization Code + PKCE)</h2>"
            f"<table border='1' cellpadding='6' style='border-collapse:collapse'>{tr}</table>{tok}</body></html>")


# ------------------------------------------------------------------ API
@app.get("/registry")
async def registry(request: Request):
    try:
        authorize("GET", "/registry", request.headers.get("authorization"))
    except HTTPException as e:
        return _err(e)
    return {name: [{"id": sid, "address": f"{a}:{p}"} for sid, a, p in await svc.discovery.instances(name, fresh=True)]
            for name in SERVICES}


@app.get("/api/outbox/{service}")
async def outbox_stats(service: str, request: Request):
    try:
        authorize("GET", "/outbox/stats", request.headers.get("authorization"))
    except HTTPException as e:
        return _err(e)
    if service not in SERVICES:
        return Response('{"detail":"unknown service"}', 404, media_type="application/json")
    ctx = current_authorization.set(request.headers.get("authorization"))
    try:
        upstream = await svc.discovery.call(service, "GET", "/outbox/stats")
    finally:
        current_authorization.reset(ctx)
    return Response(upstream.content, upstream.status_code, media_type="application/json")


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy(path: str, request: Request):
    full = "/api/" + path
    received_at = now().isoformat(timespec="milliseconds")
    for prefix, service, target in sorted(ROUTES, key=lambda r: -len(r[0])):
        if full == prefix or full.startswith(prefix + "/"):
            upstream_path = target + full[len(prefix):]
            break
    else:
        return Response('{"detail":"route not found"}', 404, media_type="application/json")
    request_id = request.headers.get("x-request-id", str(uuid.uuid4())[:8])

    # ---- автентифікація: Bearer-токен або сесія BFF (cookie)
    authorization = request.headers.get("authorization")
    session = SESSIONS.get(request.cookies.get("sid", "")) if not authorization else None
    if session:
        if request.method not in ("GET", "HEAD") and \
                not secrets.compare_digest(request.headers.get("x-csrf-token", ""), session["csrf"]):
            log.warning("CSRF: відхилено %s %s без коректного X-CSRF-Token", request.method, full)
            return JSONResponse({"error": "csrf_token_invalid"}, status_code=403)
        authorization = f"Bearer {session['access_token']}"
    try:
        claims = authorize(request.method, upstream_path, authorization)
    except HTTPException as e:
        log.info("AUTHZ: %s %s -> %d %s", request.method, full, e.status_code, e.detail.get("error_description"))
        return _err(e)

    # ---- rate limiting
    who = (claims or {}).get("sub") or (request.client.host if request.client else "?")
    retry = limiter.check(who)
    if retry is not None:
        return JSONResponse({"error": "rate_limited", "retry_after_s": round(retry, 1)}, status_code=429,
                            headers={"Retry-After": str(max(1, int(retry)))})

    params = dict(request.query_params)
    is_chain = prefix == "/api/chain"
    if is_chain:
        params["msg"] = f"{params.get('msg', '')} -> {SERVICE_NAME}[{INSTANCE}]"
    ctx = current_authorization.set(authorization)          # token relay до сервісу
    try:
        upstream = await svc.discovery.call(
            service, request.method, upstream_path, params=params, content=await request.body(),
            headers={"content-type": request.headers.get("content-type", "application/json"),
                     "x-request-id": request_id,
                     "x-forwarded-for": request.client.host if request.client else ""})
    finally:
        current_authorization.reset(ctx)
    content = upstream.content
    if is_chain and upstream.status_code == 200:
        body = upstream.json()
        body["hops"].insert(0, {"service": SERVICE_NAME, "instance": INSTANCE, "ip": svc.discovery.ip,
                                "protocol": "HTTP/1.1 " + request.method + " " + full, "at": received_at})
        content = json.dumps(body, ensure_ascii=False).encode()
    log.info("%s %s -> %s%s [%s] user=%s req=%s", request.method, full, service, upstream_path,
             upstream.status_code, (claims or {}).get("preferred_username") or (claims or {}).get("azp"), request_id)
    headers = {"X-Served-By": upstream.headers.get("x-served-by", "?"), "X-Gateway": WHO, "X-Request-Id": request_id}
    if "www-authenticate" in upstream.headers:
        headers["WWW-Authenticate"] = upstream.headers["www-authenticate"]
    return Response(content, status_code=upstream.status_code,
                    media_type=upstream.headers.get("content-type", "application/json"), headers=headers)
