from __future__ import annotations

import contextvars
import os
import re
import time

import jwt
from fastapi import HTTPException

AUTH_MODE = os.getenv("AUTH_MODE", "jwt")                       # jwt | off (off only for local debugging)
ISSUER = os.getenv("OIDC_ISSUER", "http://localhost:8180/realms/prosthesis")
JWKS_URL = os.getenv("OIDC_JWKS_URL", "http://keycloak:8080/realms/prosthesis/protocol/openid-connect/certs")
AUDIENCE = os.getenv("OIDC_AUDIENCE", "prosthesis-api")

current_authorization: contextvars.ContextVar[str | None] = contextvars.ContextVar("authorization", default=None)
current_claims: contextvars.ContextVar[dict | None] = contextvars.ContextVar("claims", default=None)

PUBLIC_PATHS = re.compile(r"^/(health|metrics|chaos)$")   # chaos is reachable only inside the internal network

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
    ("GET", r"^/chain$", None),
    ("GET", r"^/(outbox/stats|sagas|registry)$", "@clinician"),     # operational endpoints: role only
]]

# A scope alone is not enough: Keycloak issues scopes per client, so the role of the user is checked too
# (defence in depth on top of the role scope mappings in the realm).
SCOPE_ROLES: dict[str, set[str]] = {
    "profile.write": {"clinician"},
    "reports.read": {"clinician"},
}
STAFF_ROLES = {"clinician"}

_jwks: jwt.PyJWKClient | None = None


def _jwks_client() -> jwt.PyJWKClient:
    global _jwks
    if _jwks is None:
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
    if AUTH_MODE != "jwt" or method == "OPTIONS" or PUBLIC_PATHS.match(path):
        return None
    if not authorization or not authorization.lower().startswith("bearer "):
        _deny(401, "invalid_request", "missing bearer token")
    claims = verify_token(authorization.split(" ", 1)[1].strip())
    known, scope = required_scope(method, path)
    if not known:
        _deny(403, "insufficient_scope", f"no rule for {method} {path} (deny by default)")
    roles = roles_of(claims)
    if scope and scope.startswith("@"):
        if scope[1:] not in roles:
            _deny(403, "insufficient_scope", f"role {scope[1:]} required")
        return claims
    granted = set((claims.get("scope") or "").split())
    if scope and scope not in granted:
        _deny(403, "insufficient_scope", f"scope {scope} required", scope)
    need = SCOPE_ROLES.get(scope or "")
    if need and not need & roles:
        _deny(403, "insufficient_scope", f"scope {scope} requires role {'/'.join(sorted(need))}", scope)
    return claims


def roles_of(claims: dict | None) -> set[str]:
    return set(((claims or {}).get("realm_access") or {}).get("roles") or [])


def ensure_patient_access(patient_id) -> None:
    """Object-level authorization (protection against BOLA/IDOR).

    Clinicians (and service accounts with the clinician role) work with any patient, a patient works only
    with their own record: the patient id equals the Keycloak user id (claim sub). Event consumers and
    AUTH_MODE=off have no request token and are not restricted."""
    claims = current_claims.get()
    if claims is None or STAFF_ROLES & roles_of(claims):
        return
    if patient_id is None or str(patient_id) != claims.get("sub"):
        raise HTTPException(403, detail={"error": "access_denied",
                                         "error_description": "access to another patient's data is forbidden"})


def own_patient_filter() -> str | None:
    """For list endpoints: None for staff, otherwise the id of the only patient the caller may see."""
    claims = current_claims.get()
    if claims is None or STAFF_ROLES & roles_of(claims):
        return None
    return claims.get("sub") or "-"


class RateLimiter:

    def __init__(self, limit: int, window: float):
        self.limit, self.window, self.hits = limit, window, {}

    def check(self, key: str) -> float | None:
        now = time.monotonic()
        if len(self.hits) > 10_000:                     # do not let the table of keys grow without bound
            self.hits = {k: v for k, v in self.hits.items() if v and now - v[-1] < self.window}
        q = [t for t in self.hits.get(key, []) if now - t < self.window]
        if len(q) >= self.limit:
            self.hits[key] = q
            return self.window - (now - q[0])
        q.append(now)
        self.hits[key] = q
        return None
