# -*- coding: utf-8 -*-
IMG = "real5/png/"
DG = "old5/"

CORS_CODE = """app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://cad.kpi.ua"],              # лише сайт кафедри (CORS_ORIGINS у .env)
    allow_credentials=False,                           # сайт кафедри працює з Bearer-токеном, не з cookie
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Request-Id"],
    expose_headers=["X-Request-Id", "X-Served-By", "X-Gateway", "Retry-After"],
    max_age=600)

# proxy(): відповідь сервісу копіюється з власним набором заголовків, а CORS-заголовки додає
# middleware ПІСЛЯ обробника – тому gateway їх не перезаписує і не губить"""

KC_COMPOSE = """keycloak:
  image: quay.io/keycloak/keycloak:26.0.7
  command: ["start-dev", "--import-realm"]          # реалми імпортуються з infra/keycloak/realms
  environment:
    KC_HOSTNAME: http://localhost:8180              # issuer токенів = адреса для браузера
    KC_HOSTNAME_BACKCHANNEL_DYNAMIC: "true"         # сервіси звертаються за http://keycloak:8080
    KC_HEALTH_ENABLED: "true"
  volumes: ["./infra/keycloak/realms:/opt/keycloak/data/import:ro"]
  ports: ["8180:8080"]"""

REALM = """"clients": [
  {"clientId": "clinician-portal", "publicClient": true, "standardFlowEnabled": true,
   "directAccessGrantsEnabled": false, "implicitFlowEnabled": false,
   "redirectUris": ["http://localhost:8080/auth/callback"],
   "attributes": {"pkce.code.challenge.method": "S256"},
   "defaultClientScopes": ["basic", "profile", "email", "roles", "prosthesis-api-audience"],
   "optionalClientScopes": ["profile.read", "profile.write", "wear.read", "wear.write",
                            "discomfort.read", "discomfort.write", "reminders.read", "reports.read"]},
  {"clientId": "patient-app", ... "optionalClientScopes": ["profile.read", "wear.read", "wear.write",
                            "discomfort.read", "discomfort.write", "reminders.read"]},
  {"clientId": "prosthesis-agents", "serviceAccountsEnabled": true, ...}   // Client Credentials
],
"scopeMappings": [{"clientScope": "profile.write", "roles": ["clinician"]},   // scope лише для ролі
                  {"clientScope": "reports.read",  "roles": ["clinician"]}],
"users": [{"id": "0b6f3c3e-…", "username": "ivanenko", "realmRoles": ["patient"], ...}, ...],
"identityProviders": [{"alias": "kpi-sso", "providerId": "oidc", "displayName": "KPI SSO (external IdP)",
   "config": {"authorizationUrl": ".../realms/kpi-sso/protocol/openid-connect/auth",
              "tokenUrl": ".../token", "jwksUrl": ".../certs", "clientId": "prosthesis-broker",
              "pkceEnabled": "true", "validateSignature": "true", "syncMode": "IMPORT"}}],
"identityProviderMappers": [{"identityProviderMapper": "oidc-hardcoded-role-idp-mapper",
                             "config": {"role": "patient"}}]"""

PKCE_CODE = """@app.get("/auth/login")
async def login(client: str = "clinician-portal"):
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)                                   # PKCE code_verifier
    challenge = b64url(sha256(verifier))                                    # code_challenge (S256)
    PENDING[state] = {"verifier": verifier, "nonce": nonce, "client": client}
    return RedirectResponse(f"{KC_PUBLIC}/realms/prosthesis/protocol/openid-connect/auth?" + urlencode({
        "client_id": client, "response_type": "code", "scope": CLIENT_SCOPES[client],
        "redirect_uri": f"{APP_URL}/auth/callback", "state": state, "nonce": nonce,
        "code_challenge": challenge, "code_challenge_method": "S256"}))

@app.get("/auth/callback")
async def callback(code: str, state: str):
    p = PENDING.pop(state)                                                  # захист від CSRF у flow
    tokens = await http.post(f"{KC_INTERNAL}/realms/prosthesis/protocol/openid-connect/token", data={
        "grant_type": "authorization_code", "code": code, "client_id": p["client"],
        "redirect_uri": f"{APP_URL}/auth/callback", "code_verifier": p["verifier"]})
    claims = authorize("GET", "/chain", f"Bearer {tokens['access_token']}")  # повна перевірка JWT
    idt = jwt.decode(tokens["id_token"], jwks_key(tokens["id_token"]), algorithms=["RS256"],
                     audience=p["client"], issuer=ISSUER)                    # підпис ID token за JWKS
    if idt["nonce"] != p["nonce"]: raise HTTPException(400, "nonce mismatch")  # захист від replay
    SESSIONS[sid] = {"access_token": ..., "refresh_token": ..., "id_token": ..., "csrf": csrf}
    resp.set_cookie("sid", sid, httponly=True, samesite="lax")
    resp.set_cookie("csrf_token", csrf, samesite="strict")

async def _session_token(sid, session):          # access token живе 5 хв, сесія BFF – 30 хв
    if session["claims"]["exp"] - time.time() > 30:
        return session["access_token"]
    r = await token_request({"grant_type": "refresh_token", "refresh_token": session["refresh_token"],
                             "client_id": session["client"]})                # Refresh Token grant
    if r.status_code != 200:
        SESSIONS.pop(sid); return None                                       # -> 401, увійти знову
    session.update(access_token=..., refresh_token=..., claims=authorize(...))
    return session["access_token"]"""

JWT_CODE = """SCOPE_RULES = [                       # (метод, шлях сервісу) -> потрібний OAuth scope
    ("GET",  r"^/patients($|/)",            "profile.read"),
    ("POST", r"^/patients$",                "profile.write"),
    ("PUT",  r"^/patients/[^/]+/regimen$",  "profile.write"),
    ("GET",  r"^/wear-(sessions|days)",     "wear.read"),
    ("POST", r"^/wear-sessions",            "wear.write"),
    ("GET",  r"^/discomfort$",              "discomfort.read"),
    ("POST", r"^/discomfort$",              "discomfort.write"),
    ("GET",  r"^/(reminders|notifications)$", "reminders.read"),
    ("GET",  r"^/reports",                  "reports.read"), ...]   # немає правила -> 403 (deny by default)

def verify_token(token):
    key = jwks_client.get_signing_key_from_jwt(token).key          # JWKS Keycloak, кеш, ротація за kid
    return jwt.decode(token, key, algorithms=["RS256"], audience="prosthesis-api",
                      issuer="http://localhost:8180/realms/prosthesis", leeway=10,
                      options={"require": ["exp", "iat", "iss", "aud", "sub"]})

def authorize(method, path, authorization):
    if not authorization: deny(401, "invalid_request", "missing bearer token")
    claims = verify_token(authorization.split(" ", 1)[1])
    scope = required_scope(method, path)
    if scope not in claims["scope"].split():
        deny(403, "insufficient_scope", f"scope {scope} required")   # + WWW-Authenticate: Bearer …
    if scope in SCOPE_ROLES and not SCOPE_ROLES[scope] & roles_of(claims):   # scope лише разом з роллю
        deny(403, "insufficient_scope", f"scope {scope} requires role clinician")
    return claims

SCOPE_ROLES = {"profile.write": {"clinician"}, "reports.read": {"clinician"}}

def ensure_patient_access(patient_id):           # об'єктна авторизація (захист від BOLA / IDOR)
    claims = current_claims.get()                # claims поточного запиту (middleware сервісу)
    if "clinician" in roles_of(claims):
        return                                   # лікар працює з будь-яким пацієнтом
    if str(patient_id) != claims["sub"]:         # пацієнт – лише зі своїм записом (patientId = sub)
        raise HTTPException(403, {"error": "access_denied", ...})

@app.get("/discomfort")                          # так само в усіх сервісах із даними пацієнта
async def list_discomfort(patientId: uuid.UUID):
    ensure_patient_access(patientId)
    ..."""

C = []
a = C.append
a(("title",))
a(("pni", "**Тема:** Аутентифікація, авторизація, обмеження доступу"))
a(("pni", "**Ключові аспекти:** API Gateway; протоколи безпеки OAuth 2.0, OpenID Connect, JWT; rate limiting і "
          "throttling; CORS, CSRF, TLS як базові рівні захисту; Zero Trust підхід для мікросервісів."))
a(("pni", "**Свій варіант:** Хмарна інформаційна система обліку часу носіння протеза упродовж дня з "
          "нагадуванням про перерви та фіксацією дискомфорту (шкала 1-10)."))
a(("hc", "Хід роботи"))
a(("ol", [
    "Станом на даний момент з попередніх ЛР є проєкт з 2+ мікросервісами та API Gateway.",
    "За допомогою вбудованого у веб-фреймворк функціоналу дозволити сайту кафедри cad.kpi.ua доступ до ресурсу "
    "(переконатися, що API Gateway не перезаписує необхідні заголовки).",
    "За допомогою Keycloak або AWS Cognito реалізувати вхід у систему за OAuth2 Authorization Code Grant flow: "
    "налаштувати auth-сервер і підключити сторонній identity provider; захистити ендпоінти застосунку JWT-токенами; "
    "реалізувати окремі OAuth scopes для захищених ресурсів різних сервісів.",
]))
a(("break",))

a(("hc", "Виконання роботи"))
a(("task", "1. Вихідний стан проєкту"))
a(("p", "Роботу виконано на системі з попередніх лабораторних (каталог `lab5/`): шість мікросервісів на FastAPI "
        "(профіль пацієнта, облік носіння, дискомфорт, нагадування, сповіщення, звітність), edge-gateway як "
        "API Gateway, Consul, RabbitMQ з Transactional Outbox і SAGA (ЛР3). AI-агенти ЛР4 у цьому стенді не "
        "запускаються, але їхній REST-клієнт отримав підтримку OAuth 2.0 Client Credentials (сервісний "
        "клієнт `prosthesis-agents`). До `docker-compose.yml` додано Keycloak 26 як OAuth 2.0 / OpenID Connect "
        "сервер авторизації. Архітектуру безпеки показано на рис. 1."))
a(("img", DG + "fig01.png", "Рівні захисту API: CORS, OAuth 2.0/OIDC, JWT, scopes, CSRF, rate limiting, Zero Trust", 17))

a(("task", "2. Доступ для сайту кафедри cad.kpi.ua (CORS)"))
a(("p", "Браузер за політикою same-origin не дозволяє JavaScript зі сторінки `https://cad.kpi.ua` читати "
        "відповіді API з іншого origin, поки сервер явно цього не дозволить через CORS. Тому до edge-gateway "
        "підключено вбудований у FastAPI/Starlette `CORSMiddleware`. Дозволено лише origin сайту кафедри (а не "
        "`*`). Cookie-сесія BFF має `SameSite=Lax` і браузер не надсилає її в міжсайтових fetch-запитах, тому "
        "сторонній сайт працює з API лише через заголовок `Authorization: Bearer`, і `allow_credentials` вимкнено "
        "(менше прав – менше ризику); дозволено заголовки `Authorization`, `Content-Type` і "
        "`X-CSRF-Token`, а відкрито для читання (`expose_headers`) службові заголовки відповіді. "
        "Preflight-запити `OPTIONS` обробляються middleware до автентифікації, тому не вимагають токена."))
a(("code", CORS_CODE))
a(("p", "Gateway формує відповідь сам (копіює тіло і вибрані заголовки відповіді сервісу), тому було "
        "перевірено, що CORS-заголовки не губляться і не перезаписуються: `Access-Control-Allow-Origin` та "
        "`Access-Control-Expose-Headers` присутні у фінальній відповіді разом із `X-Served-By` від сервісу "
        "(рис. 2 і рис. 10). Цю перевірку виконано curl-запитами (рис. 2): preflight `OPTIONS` від сайту кафедри отримує дозвіл "
        "(`Access-Control-Allow-Origin: https://cad.kpi.ua`, дозволені методи й заголовки), а від `https://evil.example` – "
        "відмову без CORS-заголовків, тож браузер заблокує такий запит. Звичайний GET з origin кафедри містить "
        "`Access-Control-Allow-Origin` разом із `X-Served-By` від сервісу."))
a(("img", IMG + "t5_cors.png", "Перевірка CORS: preflight від cad.kpi.ua дозволено, від стороннього origin відхилено", 17))

a(("task", "3. Вхід за OAuth 2.0 Authorization Code Grant (Keycloak)"))
a(("sub", "3a. Сервер авторизації та сторонній identity provider"))
a(("p", "Keycloak запускається в контейнері й імпортує конфігурацію з файлів (`infra/keycloak/realms`, генеруються "
        "скриптом `gen_realms.py`), тож налаштування відтворюване. Реалм `prosthesis` містить ролі "
        "`clinician` і `patient`, тестових користувачів, політику паролів, захист від перебору паролів "
        "(brute force) і час життя access token 5 хв. Клієнти:"))
a(("table", "OAuth-клієнти реалму prosthesis",
   ["Клієнт", "Тип / grant", "Призначення", "Доступні scopes"],
   [["clinician-portal", "public, Authorization Code + PKCE (S256)", "портал лікаря",
     "усі 8 API-scopes (profile.write і reports.read – лише користувачам з роллю clinician)"],
    ["patient-app", "public, Authorization Code + PKCE (S256)", "застосунок пацієнта",
     "6 scopes: без profile.write і reports.read"],
    ["prosthesis-agents", "confidential, Client Credentials", "AI-агенти ЛР4 (сервісний акаунт)",
     "читання + wear/discomfort write, без profile.write"]],
   [3.3, 4.6, 3.8, 4.9]))
a(("p", "Implicit flow і Resource Owner Password Credentials вимкнено (обидва не рекомендовані OAuth 2.1). "
        "**Сторонній identity provider** підключено через identity brokering за протоколом OpenID Connect: "
        "окремий реалм `kpi-sso` грає роль зовнішнього IdP (організаційного SSO), а на сторінці входу з'являється "
        "кнопка «KPI SSO (external IdP)». Користувач, що входить через IdP, автоматично створюється в реалмі "
        "застосунку (first broker login), отримує роль `patient` через mapper, а в токен додається claim "
        "`identity_provider`. GitHub, Google чи Atlassian підключаються так само – у конфігурації змінюються лише "
        "адреси провайдера і `clientId`/`clientSecret` з консолі провайдера."))
a(("code", REALM))
a(("code", KC_COMPOSE))
a(("img", "real5/crop/kc_login.png", "Сторінка входу Keycloak з кнопкою зовнішнього IdP", 9))
a(("img", "real5/crop/kc_kpi_sso.png", "Сторінка входу зовнішнього IdP (реалм kpi-sso) під час identity brokering", 9))
a(("sub", "Authorization Code Grant + PKCE: gateway як BFF"))
a(("p", "Вхід реалізовано за схемою Backend-for-Frontend (рис. 5): gateway генерує `state`, `nonce` і PKCE "
        "`code_verifier`, перенаправляє браузер на Keycloak, а після входу обмінює одноразовий `code` на токени "
        "через back-channel. Підпис ID token перевіряється за JWKS (а `aud` має дорівнювати клієнту), `nonce` – "
        "з тим, що збережено перед редиректом. Токени зберігаються на сервері, а браузер отримує лише випадковий ідентифікатор сесії "
        "в HttpOnly cookie, тож JavaScript не має доступу до токенів (захист від XSS-крадіжки). API-клієнти "
        "(мобільний застосунок, скрипти, агенти) можуть передавати токен напряму в заголовку `Authorization`. "
        "Access token живе 5 хв, а сесія BFF – 30 хв, тому за 30 с до закінчення строку gateway сам оновлює його "
        "через Refresh Token grant; якщо Keycloak відмовив (сесію відкликано), сесія видаляється і клієнт отримує "
        "401. Вихід (`/auth/logout`) завершує й SSO-сесію Keycloak (RP-initiated logout з `id_token_hint`). "
        "Незавершені входи (`state` → PKCE verifier) зберігаються не довше 5 хв, а `/auth/login` обмежено за IP."))
a(("code", PKCE_CODE))
a(("img", DG + "fig05.png", "Діаграма послідовності Authorization Code + PKCE, виклик API з токеном", 17))
a(("p", "Результати входу трьох користувачів показано на рис. 6–8: лікар через `clinician-portal`, пацієнт через "
        "`patient-app` і користувач зовнішнього IdP. У третьому випадку видно `Identity provider: kpi-sso`, роль "
        "`patient`, призначену mapper-ом, та обмежений набір scopes. Токен у навчальному стенді показується "
        "лише в DEV-режимі (`DEV_SHOW_TOKEN=true`) для подальших тестів."))
a(("img", "real5/crop/profile_clinician.png", "Вхід лікаря (clinician-portal): усі scopes", 14))
a(("img", "real5/crop/profile_patient.png", "Вхід пацієнта (patient-app): обмежені scopes", 14))
a(("img", "real5/crop/profile_brokered.png", "Вхід через сторонній IdP (identity brokering)", 14))

a(("sub", "3b. Захист ендпоінтів JWT-токенами"))
a(("p", "Access token Keycloak – це JWT, підписаний RS256 (рис. 9). Модуль `common/security.py` перевіряє токен у "
        "**gateway і в кожному сервісі** (Zero Trust: внутрішня мережа не вважається довіреною): підпис за "
        "публічним ключем із JWKS Keycloak (ключі кешуються, при ротації підтягуються за `kid`), обмеження "
        "алгоритму `RS256` (захист від `alg=none` і плутанини алгоритмів), `exp`/`iat` з допуском 10 с, `iss`, "
        "`aud = prosthesis-api` (окремий mapper додає audience, щоб токен, виданий для іншого API, не "
        "приймався). Помилки повертаються за RFC 6750 з заголовком `WWW-Authenticate: Bearer error=…`. Для "
        "синхронних міжсервісних викликів (ЛР2) використано **token relay**: сервіс передає токен користувача "
        "далі, тож перевірка прав діє на всьому ланцюжку. Публічний лише `/health` (для Consul)."))
a(("code", JWT_CODE))
a(("img", IMG + "t5_jwt.png", "Структура access token: header, payload (claims), signature", 15))

a(("sub", "3c. Окремі OAuth scopes для ресурсів різних сервісів"))
a(("p", "Для кожного сервісу визначено пару scopes – на читання і на зміну (`profile.*`, `wear.*`, `discomfort.*`, "
        "`reminders.read`, `reports.read`). Scopes – client scopes Keycloak з назвою, описом для сторінки згоди і "
        "включенням у claim `scope`. Клієнт запитує лише потрібні scopes, а Keycloak видає тільки ті, що дозволені "
        "клієнту (**least privilege**): застосунок пацієнта не отримає `profile.write` чи `reports.read`, навіть "
        "якщо попросить. Таблиця `SCOPE_RULES` задає відповідність «метод + шлях → scope»; запит без правила "
        "відхиляється (deny by default)."))
a(("p", "Обмеження лише за клієнтом недостатнє: `clinician-portal` – публічний клієнт, і пацієнт може увійти "
        "через нього. Тому права прив'язано й до **ролі** користувача на двох рівнях: у Keycloak scopes "
        "`profile.write` і `reports.read` мають role scope mapping на роль `clinician` (Keycloak не додає такий "
        "scope у токен користувачу без ролі, хоч би через який клієнт той входив), а в `common/security.py` "
        "таблиця `SCOPE_ROLES` повторно перевіряє роль з claim `realm_access.roles` (defense in depth). "
        "Службові ендпоінти (`/registry`, `/outbox/stats`, `/sagas`) доступні лише ролі `clinician`."))
a(("p", "Scope відповідає на питання «яку дію можна виконувати», але не «з якими даними». Щоб пацієнт не "
        "читав і не змінював дані інших пацієнтів (вразливість BOLA/IDOR, № 1 в OWASP API Security Top 10), "
        "додано **об'єктну авторизацію**: ідентифікатор запису пацієнта дорівнює ідентифікатору його облікового "
        "запису в Keycloak (claim `sub`; лікар реєструє пацієнта з полем `accountId`). Middleware сервісу кладе "
        "claims перевіреного токена в контекст запиту, а кожен ендпоінт з даними пацієнта викликає "
        "`ensure_patient_access`: роль `clinician` має доступ до всіх пацієнтів, пацієнт – лише до запису з "
        "`patientId = sub`. Для ендпоінтів з ідентифікатором сесії чи нагадування власника спершу читають з БД, "
        "а пошук пацієнтів для ролі `patient` повертає лише власний запис."))
a(("sub", "Тестування"))
a(("p", "Скрипт `scripts/auth_demo.py` перевіряє сценарії з токенами, отриманими під час входу (рис. 10):"))
a(("ul", [
    "без токена – 401; токен зі зміненим payload (додано scope `admin`) – 401 `InvalidSignatureError`; токен з "
    "`alg=none` – 401;",
    "лікар реєструє пацієнта Ivanenko з його `accountId` та ще одного пацієнта, призначає режим і читає звіт – "
    "201/200;",
    "пацієнт читає власний профіль (200), але запит до профілю, історії дискомфорту чи запис дискомфорту іншого "
    "пацієнта – **403 access_denied**, а пошук повертає лише власний запис; змінити режим чи прочитати звіт – "
    "**403 insufficient_scope**; старт власної сесії (202) працює завдяки token relay: wear-tracking-service "
    "викликає profile-service з тим самим токеном (`profile.read`);",

    "прямий виклик `wear-tracking-service:8000` в обхід gateway без токена – 401, з токеном – 200 (Zero Trust);",
    "сервісний акаунт агентів (Client Credentials) читає дані, але не змінює режим – 403;",
    "rate limiting: з 40 запитів поспіль від одного користувача 17 отримали **429** із `Retry-After` (ліміт 30 "
    "за 10 с); запити без токена обмежуються за IP ще до перевірки токена;",
    "CORS preflight від `cad.kpi.ua` – 200 з `Access-Control-Allow-Origin` (без `Allow-Credentials`), від "
    "стороннього origin – 400;",
    "CSRF: змінюючий запит з cookie-сесією без `X-CSRF-Token` – 403, з токеном – 201.",
]))
a(("p", "Окремо перевірено вхід пацієнта через `clinician-portal`: токен містить ті самі scopes, що й через "
        "`patient-app`, – без `profile.write` і `reports.read` (role scope mapping). Оновлення токена перевірено "
        "запитом через cookie-сесію через 4 хв 50 с після входу: запит виконано (200), а в журналі gateway "
        "з'явився запис `AUTH: access token refreshed`."))
a(("img", IMG + "t5_auth.png", "Перевірка автентифікації, scopes, Zero Trust, Client Credentials, rate limiting, CORS і CSRF", 17))
a(("img", IMG + "t5_gw.png", "Журнал gateway: вхід користувачів і відмови в доступі", 17))
a(("p", "**Додаткові рівні захисту.** CSRF: для cookie-сесій BFF змінюючі запити потребують заголовка "
        "`X-CSRF-Token`, що збігається з cookie `csrf_token` (double submit), а сесійний cookie має "
        "`SameSite=Lax` і `HttpOnly`; запити з Bearer-токеном CSRF не загрожує. Rate limiting і throttling – на двох рівнях: до "
        "автентифікації – 100 запитів / 10 с на IP (захищає від потоку запитів з неправильними токенами і від "
        "переповнення `/auth/login`), після неї – ковзне вікно 30 запитів / 10 с на суб'єкта (`sub` токена); "
        "відповідь 429 з `Retry-After`. Якщо змінну `AUTH_MODE` не задано, сервіси працюють у режимі `jwt` "
        "(безпечне значення за замовчуванням). "
        "TLS: у стенді HTTP використано лише для `localhost`; для розгортання передбачено TLS-термінацію на "
        "gateway (`secure`-cookie вмикається автоматично для https), `sslRequired=external` у Keycloak і HSTS. "
        "MFA: у Keycloak вмикається як обов'язкова дія Configure OTP або умовний flow для ролі `clinician`."))

a(("hc", "Висновки"))
a(("p", "У роботі API системи обліку носіння протеза захищено за стандартними протоколами. Сайт кафедри cad.kpi.ua "
        "отримав доступ до ресурсу через CORS, налаштований вбудованим middleware фреймворку, що підтверджено "
        "і заголовками, і реальним браузером: сторонній origin блокується. Вхід реалізовано через Keycloak за "
        "OAuth 2.0 Authorization Code Grant з PKCE, gateway працює як BFF і зберігає токени на сервері. "
        "Підключено сторонній identity provider через OIDC identity brokering, користувачі якого автоматично "
        "отримують роль пацієнта."))
a(("p", "Усі ендпоінти захищено JWT: підпис RS256 за JWKS, термін дії, issuer і audience перевіряються і на "
        "gateway, і в кожному сервісі (Zero Trust), а token relay зберігає контекст користувача в міжсервісних "
        "викликах. Окремі OAuth scopes для кожного сервісу, різні набори scopes для клієнтів і прив'язка "
        "критичних scopes до ролі реалізують принцип найменших привілеїв: ні пацієнт (через будь-який клієнт), ні "
        "AI-агенти не можуть отримати права на зміну режиму носіння. Об'єктна авторизація не дає пацієнту "
        "доступу до чужих даних. Додано оновлення токенів через refresh token, CSRF-захист cookie-сесій і rate "
        "limiting до й після автентифікації. Для продакшену "
        "лишається TLS, зберігання сесій BFF у Redis замість пам'яті, MFA для лікарів і централізований аудит "
        "входів."))
a(("break",))

a(("hc", "Контрольні питання"))


def q(t, *ps):
    a(("task", t))
    for x in ps:
        a(x if isinstance(x, tuple) else ("p", x))


q("1. Що таке JWT та з яких частин він складається?",
  "JWT (JSON Web Token, RFC 7519) – компактний самодостатній формат передачі тверджень (claims) між сторонами, "
  "захищений цифровим підписом (JWS) або шифруванням (JWE). Це рядок із трьох частин у Base64URL, розділених "
  "крапками: `header.payload.signature`.",
  ("ul", ["**Header** – метадані: алгоритм підпису (`alg`: RS256, ES256, HS256), тип (`typ: JWT`), ідентифікатор "
          "ключа (`kid`) для пошуку в JWKS;",
          "**Payload** – claims: зареєстровані (`iss` – видавець, `sub` – суб'єкт, `aud` – отримувач, `exp` – "
          "термін дії, `iat`, `nbf`, `jti`), публічні та приватні (`scope`, `realm_access.roles`, `azp`, "
          "`preferred_username`). Payload лише закодований, а не зашифрований, тому секрети в ньому не "
          "зберігають;",
          "**Signature** – підпис `header.payload` закритим ключем (RS256/ES256) або спільним секретом (HS256). "
          "Отримувач перевіряє цілісність і автентичність без звернення до сервера авторизації."]),
  "Під час перевірки обов'язково фіксують дозволені алгоритми, перевіряють `exp`, `iss`, `aud`, а через "
  "неможливість відкликати токен до закінчення строку роблять access token короткоживучим (5 хв) і "
  "використовують refresh token.")

q("2. Чим відрізняється автентифікація від авторизації?",
  "**Автентифікація** (AuthN) відповідає на питання «хто ти?»: перевірка, що суб'єкт є тим, за кого себе "
  "видає (пароль, OTP/MFA, сертифікат, біометрія, вхід через IdP). Результат – встановлена ідентичність "
  "(у нас – ID token OIDC і claim `sub`). **Авторизація** (AuthZ) відповідає на питання «що тобі дозволено?»: "
  "рішення, чи може автентифікований суб'єкт виконати дію над ресурсом (ролі RBAC, атрибути ABAC, OAuth "
  "scopes, політики). Автентифікація передує авторизації; помилка автентифікації – HTTP 401 Unauthorized, "
  "авторизації – 403 Forbidden. OAuth 2.0 – протокол делегованої авторизації, а OpenID Connect додає до нього "
  "автентифікацію. У роботі Keycloak автентифікує користувача, а gateway і сервіси авторизують запит за "
  "scope токена, роллю користувача і належністю даних (пацієнт – лише свої записи).")

q("3. Поясніть least privilege principle.",
  "Принцип найменших привілеїв: кожен користувач, процес, сервіс чи токен має лише мінімальні права, "
  "необхідні для його задачі, і лише на потрібний час. Це зменшує площу атаки і шкоду від компрометації: "
  "викрадений токен застосунку пацієнта не дозволить змінювати режими чи читати звіти інших. Практики: "
  "дрібногранулярні scopes і ролі замість «адмін для всіх», окремі клієнти з різними наборами дозволених "
  "scopes, короткоживучі токени, сервісні акаунти з мінімальними правами (агенти без `profile.write`), "
  "окремі облікові записи БД для сервісів, мінімальні права контейнерів (користувач не root), deny by "
  "default для невідомих маршрутів, регулярний перегляд доступів. У Zero Trust принцип застосовується і "
  "всередині мережі: сервіс перевіряє права на кожен запит.")

q("4. Що таке OAuth2 Grant flows.",
  "Grant flow (тип дозволу) – спосіб, яким клієнт отримує access token від сервера авторизації:",
  ("ul", ["**Authorization Code** – користувач входить на сервері авторизації, клієнт отримує одноразовий "
          "`code` через redirect і обмінює його на токени через back-channel. З **PKCE** (code_verifier / "
          "code_challenge) рекомендований для всіх клієнтів, зокрема SPA та мобільних (OAuth 2.1);",
          "**Client Credentials** – для взаємодії «сервіс–сервіс» без користувача: клієнт автентифікується "
          "своїм секретом чи сертифікатом (у роботі – AI-агенти та генератор навантаження);",
          "**Device Authorization** – для пристроїв без браузера (Smart TV, CLI): користувач підтверджує код "
          "на іншому пристрої;",
          "**Refresh Token** – отримання нового access token без повторного входу;",
          "**Implicit** (токен одразу в URL) і **Resource Owner Password Credentials** (клієнт отримує пароль "
          "користувача) – застарілі й небезпечні, виключені з OAuth 2.1;",
          "розширення: Token Exchange (RFC 8693) для делегування між сервісами, JWT Bearer, CIBA."]))

q("5. Що таке OIDC.",
  "OpenID Connect – шар ідентифікації поверх OAuth 2.0. OAuth відповідає на питання «до чого клієнт має доступ», "
  "а OIDC стандартизує «хто користувач». Він додає: scope `openid`; **ID Token** – JWT з інформацією про "
  "автентифікацію (`sub`, `iss`, `aud` = client_id, `exp`, `auth_time`, `nonce`, `acr`/`amr`, профільні claims); "
  "ендпоінт **UserInfo**; **Discovery** (`/.well-known/openid-configuration`) з адресами ендпоінтів і "
  "підтримуваними алгоритмами; **JWKS** з публічними ключами; стандартні scopes `profile`, `email`, `address`, "
  "`phone`; механізми виходу (RP-initiated, front/back-channel logout); динамічну реєстрацію клієнтів. "
  "OIDC – основа SSO та identity federation: у роботі зовнішній IdP підключено саме як OIDC-провайдер, а "
  "gateway перевіряє `nonce` з ID token.")

q("6. CORS.",
  "Cross-Origin Resource Sharing – механізм, що дозволяє серверу послабити Same-Origin Policy браузера і "
  "вказати, яким іншим origin (схема + хост + порт) дозволено читати його відповіді з JavaScript. Для простих "
  "запитів браузер додає заголовок `Origin`, і якщо у відповіді немає відповідного "
  "`Access-Control-Allow-Origin`, відповідь не віддається скрипту. Для непростих запитів (методи PUT/DELETE, "
  "заголовки `Authorization`, `Content-Type: application/json`) браузер спочатку надсилає **preflight** "
  "`OPTIONS` з `Access-Control-Request-Method/Headers`, а сервер відповідає дозволеними методами, заголовками і "
  "`Access-Control-Max-Age`. Для передачі cookie потрібні `Access-Control-Allow-Credentials: true` і конкретний "
  "origin (не `*`). `Access-Control-Expose-Headers` визначає, які заголовки відповіді доступні JS.",
  "CORS – це захист користувачів браузера, а не API: він не обмежує curl чи інші сервери і не замінює "
  "автентифікацію. Помилки конфігурації – `*` з credentials, віддзеркалення будь-якого Origin, дозвіл `null`. "
  "У мікросервісах CORS налаштовують в одному місці (gateway), стежачи, щоб проксі не дублював і не "
  "перезаписував заголовки.")
