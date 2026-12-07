#!/usr/bin/env python3
import json
from pathlib import Path

HERE = Path(__file__).parent / "realms"
PUBLIC = "http://localhost:8180"
INTERNAL = "http://localhost:8080"
APP = "http://localhost:8080"           # API Gateway (BFF)
# Fixed Keycloak user id of the demo patient: the clinician registers the patient record with this id
# (accountId), so claim sub of the patient's token == patientId and the patient sees only own data.
IVANENKO_ID = "0b6f3c3e-5d2a-4f61-9a7e-3c1d2e4f5a60"

# Scopes that only a clinician may receive, whatever client asks for them (role scope mappings:
# Keycloak puts such a scope into the token only if the user has one of the listed roles).
ROLE_ONLY_SCOPES = {"profile.write": ["clinician"], "reports.read": ["clinician"]}

API_SCOPES = {
    "profile.read": "Read patient profile and regimen",
    "profile.write": "Register patients and prescribe regimens",
    "wear.read": "View wear sessions",
    "wear.write": "Start and stop wear sessions",
    "discomfort.read": "View discomfort scores",
    "discomfort.write": "Report discomfort",
    "reminders.read": "View reminders and notifications",
    "reports.read": "View reports",
}


def mapper(name, kind, **config):
    return {"name": name, "protocol": "openid-connect", "protocolMapper": kind,
            "config": {"access.token.claim": "true", "introspection.token.claim": "true", **config}}


def attr(name, attribute, claim):
    return mapper(name, "oidc-usermodel-attribute-mapper", **{"user.attribute": attribute, "claim.name": claim,
                  "jsonType.label": "String", "id.token.claim": "true", "userinfo.token.claim": "true"})


client_scopes = [
    {"name": "basic", "protocol": "openid-connect", "attributes": {"include.in.token.scope": "false"},
     "protocolMappers": [mapper("sub", "oidc-sub-mapper"),
                         mapper("auth_time", "oidc-usersessionmodel-note-mapper", **{
                             "user.session.note": "AUTH_TIME", "claim.name": "auth_time", "jsonType.label": "long",
                             "id.token.claim": "true"}),
                         mapper("identity provider", "oidc-usersessionmodel-note-mapper", **{
                             "user.session.note": "identity_provider", "claim.name": "identity_provider",
                             "jsonType.label": "String", "id.token.claim": "true"})]},
    {"name": "profile", "protocol": "openid-connect", "attributes": {"include.in.token.scope": "true"},
     "protocolMappers": [attr("username", "username", "preferred_username"),
                         attr("given name", "firstName", "given_name"),
                         attr("family name", "lastName", "family_name"),
                         mapper("full name", "oidc-full-name-mapper", **{"id.token.claim": "true",
                                                                         "userinfo.token.claim": "true"})]},
    {"name": "email", "protocol": "openid-connect", "attributes": {"include.in.token.scope": "true"},
     "protocolMappers": [attr("email", "email", "email")]},
    {"name": "roles", "protocol": "openid-connect", "attributes": {"include.in.token.scope": "false"},
     "protocolMappers": [mapper("realm roles", "oidc-usermodel-realm-role-mapper", **{
         "claim.name": "realm_access.roles", "jsonType.label": "String", "multivalued": "true"})]},
    {"name": "prosthesis-api-audience", "protocol": "openid-connect",
     "attributes": {"include.in.token.scope": "false"},
     "protocolMappers": [mapper("audience", "oidc-audience-mapper", **{
         "included.custom.audience": "prosthesis-api", "id.token.claim": "false"})]},
] + [{"name": s, "protocol": "openid-connect", "description": d,
      "attributes": {"include.in.token.scope": "true", "display.on.consent.screen": "true",
                     "consent.screen.text": d}} for s, d in API_SCOPES.items()]

DEFAULT = ["basic", "profile", "email", "roles", "prosthesis-api-audience"]

prosthesis = {
    "realm": "prosthesis", "enabled": True, "displayName": "Prosthesis Wear - sign in",
    "sslRequired": "none",
    "accessTokenLifespan": 300, "ssoSessionIdleTimeout": 1800,
    "bruteForceProtected": True, "failureFactor": 5,
    "passwordPolicy": "length(10) and upperCase(1) and digits(1) and specialChars(1)",
    "roles": {"realm": [{"name": "clinician", "description": "Prosthetist"},
                        {"name": "patient", "description": "Patient"}]},
    "clientScopes": client_scopes,
    "defaultDefaultClientScopes": DEFAULT,
    "users": [
        {"username": "dr.petrenko", "enabled": True, "email": "petrenko@clinic.test", "emailVerified": True,
         "firstName": "Petro", "lastName": "Petrenko", "realmRoles": ["clinician"],
         "credentials": [{"type": "password", "value": "Clinician#2026", "temporary": False}]},
        {"id": IVANENKO_ID, "username": "ivanenko", "enabled": True, "email": "ivanenko@patient.test", "emailVerified": True,
         "firstName": "Oleh", "lastName": "Ivanenko", "realmRoles": ["patient"],
         "credentials": [{"type": "password", "value": "Patient#2026x", "temporary": False}]},
        {"username": "service-account-load-generator", "enabled": True,
         "serviceAccountClientId": "load-generator", "realmRoles": ["clinician"]},
        {"username": "service-account-prosthesis-agents", "enabled": True,
         "serviceAccountClientId": "prosthesis-agents", "realmRoles": ["clinician"]},
    ],
    "scopeMappings": [{"clientScope": scope, "roles": roles} for scope, roles in ROLE_ONLY_SCOPES.items()],
    "clients": [
        {"clientId": "clinician-portal", "name": "Clinician portal", "publicClient": True,
         "standardFlowEnabled": True, "directAccessGrantsEnabled": False, "implicitFlowEnabled": False,
         "redirectUris": [f"{APP}/auth/callback"], "webOrigins": [APP, "https://cad.kpi.ua"],
         "attributes": {"pkce.code.challenge.method": "S256", "post.logout.redirect.uris": f"{APP}/*"},
         "defaultClientScopes": DEFAULT, "optionalClientScopes": list(API_SCOPES)},
        {"clientId": "patient-app", "name": "Patient mobile app", "publicClient": True,
         "standardFlowEnabled": True, "directAccessGrantsEnabled": False,
         "redirectUris": [f"{APP}/auth/callback"], "webOrigins": [APP],
         "attributes": {"pkce.code.challenge.method": "S256"},
         "defaultClientScopes": DEFAULT,
         "optionalClientScopes": ["profile.read", "wear.read", "wear.write", "discomfort.read",
                                  "discomfort.write", "reminders.read"]},
        {"clientId": "prosthesis-agents", "name": "AI agents (lab 4), client credentials", "publicClient": False,
         "secret": "agents-test-secret", "serviceAccountsEnabled": True, "standardFlowEnabled": False,
         "directAccessGrantsEnabled": False,
         "defaultClientScopes": ["basic", "roles", "prosthesis-api-audience", "profile.read", "wear.read",
                                 "wear.write", "discomfort.read", "discomfort.write", "reports.read"]},
        {"clientId": "load-generator", "name": "Load generator (lab 6)", "publicClient": False,
         "secret": "load-test-secret", "serviceAccountsEnabled": True, "standardFlowEnabled": False,
         "defaultClientScopes": DEFAULT + list(API_SCOPES)},
    ],
    "identityProviders": [{
        "alias": "kpi-sso", "displayName": "KPI SSO (external IdP)", "providerId": "oidc", "enabled": True,
        "trustEmail": True, "storeToken": False, "firstBrokerLoginFlowAlias": "first broker login",
        "config": {
            "authorizationUrl": f"{PUBLIC}/realms/kpi-sso/protocol/openid-connect/auth",
            "tokenUrl": f"{INTERNAL}/realms/kpi-sso/protocol/openid-connect/token",
            "userInfoUrl": f"{INTERNAL}/realms/kpi-sso/protocol/openid-connect/userinfo",
            "jwksUrl": f"{INTERNAL}/realms/kpi-sso/protocol/openid-connect/certs",
            "logoutUrl": f"{PUBLIC}/realms/kpi-sso/protocol/openid-connect/logout",
            "issuer": f"{PUBLIC}/realms/kpi-sso", "validateSignature": "true", "useJwksUrl": "true",
            "clientId": "prosthesis-broker", "clientSecret": "broker-test-secret",
            "clientAuthMethod": "client_secret_post", "defaultScope": "openid profile email",
            "syncMode": "IMPORT", "pkceEnabled": "true", "pkceMethod": "S256"}}],
    "identityProviderMappers": [{
        "name": "default patient role", "identityProviderAlias": "kpi-sso",
        "identityProviderMapper": "oidc-hardcoded-role-idp-mapper",
        "config": {"role": "patient", "syncMode": "INHERIT"}}],
}

kpi = {
    "realm": "kpi-sso", "enabled": True, "displayName": "KPI SSO (demo external IdP)",
    "sslRequired": "none",
    "users": [{"username": "student.kpi", "enabled": True, "email": "student@kpi.test", "emailVerified": True,
               "firstName": "Mariia", "lastName": "Kovalenko",
               "credentials": [{"type": "password", "value": "Student#2026", "temporary": False}]}],
    "clients": [{"clientId": "prosthesis-broker", "name": "Prosthesis Wear (broker)", "publicClient": False,
                 "secret": "broker-test-secret", "standardFlowEnabled": True, "directAccessGrantsEnabled": False,
                 "redirectUris": [f"{PUBLIC}/realms/prosthesis/broker/kpi-sso/endpoint"],
                 "attributes": {"pkce.code.challenge.method": "S256"}}],
}

(HERE / "prosthesis-realm.json").write_text(json.dumps(prosthesis, ensure_ascii=False, indent=2))
(HERE / "kpi-sso-realm.json").write_text(json.dumps(kpi, ensure_ascii=False, indent=2))
print("ok")
