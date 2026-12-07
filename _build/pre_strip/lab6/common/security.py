"""ЛР5: перевірка JWT (OAuth 2.0 access token від Keycloak) і авторизація за OAuth scopes.

Використовується і в API Gateway, і в кожному сервісі (Zero Trust: внутрішня мережа не вважається
довіреною – сервіс сам перевіряє підпис, термін дії, issuer, audience і scope токена).
"""
from __future__ import annotations

import contextvars
import os
import re
import time

import jwt
from fastapi import HTTPException

AUTH_MODE = os.getenv("AUTH_MODE", "off")                       # off | jwt
ISSUER = os.getenv("OIDC_ISSUER", "http://localhost:8180/realms/prosthesis")
JWKS_URL = os.getenv("OIDC_JWKS_URL", "http://keycloak:8080/realms/prosthesis/protocol/openid-connect/certs")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "prosthesis-api")

# Токен поточного запиту – для token relay у синхронних міжсервісних викликах
current_authorization: contextvars.ContextVar[str | None] = contextvars.ContextVar("authorization", default=None)

PUBLIC_PATHS = re.compile(r"^/(health|metrics|chaos)$")   # chaos is reachable only inside the internal network

# (HTTP-метод, шлях внутрішнього API) -> потрібний OAuth scope; None = достатньо валідного токена
SCOPE_RULES: list[tuple[str, re.Pattern, str | None]] = [(m, re.compile(p), s) for m, p, s in [
    ("GET", r"^/patients($|/)", "profile.read"),
    ("POST", r"^/patients$", "profile.write"),
    ("PUT", r"^/patients/[^/]+/regimen$", "profile.write"),
    ("GET", r"^/wear-(sessions|days)($|/)", "wear.read"),
    ("POST", r"^/wear-sessions($|/)", "wear.write"),
    ("GET", r"^/discomfort$", "discomfort.read"),
    ("POST", r"^/discomfort$", "discomfort.write"),
    ("GET", r"^/(reminders|notifications)$", "reminders.read"),
    ("POST", r"^/reminders/[^/]+/ack$", "wear.write"),
    ("GET", r"^/reports($|/)", "reports.read"),
    ("GET", r"^/(chain|outbox/stats|sagas|registry)", None),
]]

_jwks: jwt.PyJWKClient | None = None


def _jwks_client() -> jwt.PyJWKClient:
    global _jwks
    if _jwks is None:   # ключі кешуються; при ротації (невідомий kid) PyJWKClient перечитує JWKS
        _jwks = jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=300, timeout=5)
    return _jwks


def required_scope(method: str, path: str) -> tuple[bool, str | None]:
    for m, rx, scope in SCOPE_RULES:
        if m == method and rx.search(path):
            return True, scope
    return False, None


def _deny(status: int, error: str, description: str, scope: str | None = None):
    hdr = f'Bearer realm="prosthesis", error="{error}", error_description="{description}"'
    if scope:
        hdr += f', scope="{scope}"'
    raise HTTPException(status, detail={"error": error, "error_description": description},
                        headers={"WWW-Authenticate": hdr})


def verify_token(token: str) -> dict:
    try:
        key = _jwks_client().get_signing_key_from_jwt(token).key
        return jwt.decode(token, key, algorithms=["RS256"], audience=AUDIENCE, issuer=ISSUER, leeway=10,
                          options={"require": ["exp", "iat", "iss", "aud", "sub"]})
    except jwt.ExpiredSignatureError:
        _deny(401, "invalid_token", "token expired")
    except jwt.InvalidAudienceError:
        _deny(401, "invalid_token", "wrong audience")
    except jwt.InvalidIssuerError:
        _deny(401, "invalid_token", "wrong issuer")
    except jwt.PyJWTError as e:
        _deny(401, "invalid_token", type(e).__name__)


def authorize(method: str, path: str, authorization: str | None) -> dict | None:
    """Повертає claims токена або кидає 401/403. Шлях – внутрішній шлях сервісу."""
    if AUTH_MODE != "jwt" or method == "OPTIONS" or PUBLIC_PATHS.match(path):
        return None
    if not authorization or not authorization.lower().startswith("bearer "):
        _deny(401, "invalid_request", "missing bearer token")
    claims = verify_token(authorization.split(" ", 1)[1].strip())
    known, scope = required_scope(method, path)
    if not known:
        _deny(403, "insufficient_scope", f"no rule for {method} {path} (deny by default)")
    granted = set((claims.get("scope") or "").split())
    if scope and scope not in granted:
        _deny(403, "insufficient_scope", f"scope {scope} required", scope)
    return claims


class RateLimiter:
    """Sliding window: не більше N запитів за W секунд на суб'єкта (sub токена або IP)."""

    def __init__(self, limit: int, window: float):
        self.limit, self.window, self.hits = limit, window, {}

    def check(self, key: str) -> float | None:
        now = time.monotonic()
        q = [t for t in self.hits.get(key, []) if now - t < self.window]
        if len(q) >= self.limit:
            self.hits[key] = q
            return self.window - (now - q[0])
        q.append(now)
        self.hits[key] = q
        return None
