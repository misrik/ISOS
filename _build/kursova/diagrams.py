"""All coursework figures -> kursova/fig/*.svg (then render.py makes PNGs)."""
import sys
from pathlib import Path

from svg import PAL, SVG, Seq, tw

FIG = Path(__file__).parent / "fig"
FIG.mkdir(exist_ok=True)
FIGS = {}


def fig(fn):
    FIGS[fn.__name__] = fn
    return fn


def ellipse(s, cx, cy, rx, ry, text, color="blue", size=15):
    f, st = PAL[color]
    s.add(f'<ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{f}" stroke="{st}" stroke-width="2"/>')
    rows = text.split("\n")
    s.lines(cx, cy - (len(rows) - 1) * size * 0.62 + size * 0.35, rows, size=size, lh=size * 1.25)


# ------------------------------------------------------------------ 1.1 use cases (CIM)
@fig
def usecase():
    s = SVG(1260, 760)
    s.rect(300, 20, 660, 720, "gray", rx=16, fill="#fbfcfe")
    s.text(630, 52, "Хмарна система обліку носіння протеза", size=18, weight="bold")
    uc = {
        "reg": (470, 115, "Зареєструвати пацієнта"),
        "regimen": (470, 200, "Призначити режим носіння\n(ліміт, перерва, денна ціль)"),
        "start": (790, 115, "Почати сесію носіння"),
        "stop": (790, 200, "Завершити сесію носіння"),
        "remind": (790, 295, "Отримати нагадування\nпро перерву"),
        "ack": (790, 385, "Підтвердити нагадування"),
        "disc": (790, 480, "Повідомити про дискомфорт\n(оцінка 1-10, локалізація)"),
        "alert": (470, 420, "Отримати сповіщення про\nвисокий дискомфорт"),
        "report": (470, 520, "Переглянути денний звіт\nта історію дискомфорту"),
        "ai": (630, 650, "Виконати дію через ШІ-агента\n(MCP-інструменти)"),
    }
    for k, (x, y, t) in uc.items():
        ellipse(s, x, y, 150 if "\n" in t else 140, 36 if "\n" in t else 30, t,
                color="orange" if k in ("start", "stop", "remind", "disc", "ack") else "blue", size=14.5)
    s.actor(150, 210, "Клініцист\n(протезист)")
    s.actor(1110, 210, "Пацієнт")
    s.actor(1110, 560, "Планувальник\n(час)")
    s.actor(150, 590, "ШІ-агент")
    c = "#475569"
    for k in ("reg", "regimen", "alert", "report"):
        x, y, _ = uc[k]
        s.arrow([(175, 245), (x - 150, y)], head=None, color=c, sw=1.6)
    for k in ("start", "stop", "remind", "ack", "disc", "report"):
        x, y, _ = uc[k]
        s.arrow([(1085, 245), (x + 150 if k != "report" else x + 150, y)], head=None, color=c, sw=1.6)
    s.arrow([(1085, 590), (uc["remind"][0] + 150, uc["remind"][1] + 10)], head=None, color=c, sw=1.6)
    s.arrow([(175, 620), (480, 650)], head=None, color=c, sw=1.6)
    # include / extend
    s.arrow([(790, 145), (790, 162)], "«include» перевірка режиму", dash=True, head="open", color="#7e22ce",
            ldx=8, ldy=10, lanchor="start", lsize=12.5)
    s.arrow([(790, 260), (790, 235)], None, dash=True, head="open", color="#7e22ce")
    s.text(800, 252, "«extend»", size=12.5, anchor="start", color="#7e22ce")
    s.arrow([(640, 480), (620, 438)], "«extend» оцінка ≥ 7", dash=True, head="open", color="#7e22ce", lsize=12.5,
            ldy=-4)
    s.arrow([(470, 236), (470, 382)], None, dash=True, head=None, color="#fff", sw=0.1)
    s.save(FIG / "usecase.svg")


# ------------------------------------------------------------------ 1.4 context map
@fig
def contextmap():
    s = SVG(1300, 860)
    B = {
        "iam": (40, 40, 330, 120, "Identity & Access", ["Generic · Keycloak (OIDC)"], "gray"),
        "prof": (485, 40, 330, 120, "Patient & Prosthesis Profile", ["Supporting · пацієнт, режим"], "green"),
        "rep": (930, 40, 330, 120, "Reporting & Analytics", ["Supporting · денні звіти"], "teal"),
        "wear": (40, 330, 330, 130, "Wear Tracking", ["Core · сесії, день носіння", "SAGA StartWearSession"], "orange"),
        "rem": (485, 330, 330, 130, "Break Reminders", ["Core · правило перерв,", "розклад нагадувань"], "orange"),
        "disc": (930, 330, 330, 130, "Discomfort Monitoring", ["Core · оцінки 1-10,", "поріг високого болю"], "orange"),
        "notif": (485, 620, 330, 120, "Notifications", ["Generic · push / e-mail"], "purple"),
        "ehr": (40, 640, 300, 100, "EHR / FHIR", ["зовнішня система (план)"], "white"),
        "push": (950, 640, 300, 100, "Push / SMTP провайдери", ["зовнішні сервіси"], "white"),
    }
    for k, (x, y, w, h, t, sub, c) in B.items():
        s.box(x, y, w, h, t, sub, c, size=17, dash=k in ("ehr", "push"))
    s.text(650, 820, "U — upstream (постачальник), D — downstream (споживач); суцільна лінія — синхронний REST, "
                     "пунктир — події RabbitMQ", size=14, color="#334155")
    blue, red, gr = "#4338ca", "#b91c1c", "#15803d"

    def tag(x, y, t, col="#334155"):
        w = tw(t, 13) + 12
        s.add(f'<rect x="{x - w / 2}" y="{y - 14}" width="{w}" height="20" rx="4" fill="#fff" stroke="{col}" '
              f'stroke-width="1.3"/>')
        s.text(x, y + 1, t, size=13, color=col, weight="bold")

    # IAM -> all (conformist)
    s.arrow([(370, 100), (485, 100)], "JWT", color="#334155", head=None, ldy=-10)
    tag(395, 125, "U · OHS"); tag(458, 125, "D · CF")
    s.arrow([(205, 160), (205, 330)], "OIDC/JWT\nConformist", color="#334155", head=None, ldx=12, lanchor="start",
            ldy=0)
    # profile -> wear (customer/supplier, REST)
    s.arrow([(560, 160), (330, 330)], "GET regimen (REST)\nCustomer–Supplier", color=blue, lpos=0.45, ldx=-20,
            ldy=-2)
    tag(575, 182, "U · OHS/PL", blue); tag(310, 312, "D · ACL", blue)
    # profile -> rem (event regimen inside wear.session.started)
    s.arrow([(650, 160), (650, 330)], "regimen у події\nwear.session.started", color=blue, dash=True, ldx=10,
            lanchor="start", ldy=4)
    # profile -> rep (events + REST timezone)
    s.arrow([(815, 100), (930, 100)], "події profile.*\nGET timezone", color=gr, dash=True, ldy=-10)
    # wear <-> rem saga
    s.arrow([(370, 375), (485, 375)], "wear.session.*", color=red, dash=True, ldy=-10)
    s.arrow([(485, 420), (370, 420)], "reminder.scheduled", color=red, dash=True, ldy=22)
    tag(395, 450, "Partnership (SAGA)", red)
    # disc -> wear (REST active session)
    s.arrow([(930, 470), (930, 520), (205, 520), (205, 462)], "GET /wear-sessions/active (REST, Customer–Supplier)",
            color=blue, lpos=0.4, ldy=-8)
    # disc -> rem event
    s.arrow([(930, 395), (815, 395)], "discomfort.\nhigh_detected", color=red, dash=True, ldy=-6)
    # notifications downstream of rem/disc/wear
    s.arrow([(650, 460), (650, 620)], "reminder.break.*", color="#7e22ce", dash=True, ldx=10, lanchor="start", ldy=4)
    s.arrow([(1095, 460), (1095, 560), (790, 620)], "discomfort.high_detected", color="#7e22ce", dash=True,
            lpos=0.55, ldy=-6)
    s.arrow([(260, 520), (260, 580), (520, 620)], "wear.session.cancelled", color="#7e22ce", dash=True, lpos=0.62,
            ldy=-6)
    s.arrow([(815, 690), (950, 690)], "ACL", color="#7e22ce", ldy=-8)
    s.arrow([(340, 690), (485, 690)], "ACL (план)", color="#334155", dash=True, ldy=-8, head=None)
    # reporting subscribes to everything
    s.arrow([(1095, 330), (1095, 160)], "підписка «#»\n(Published Language)", color=gr, dash=True, ldx=10,
            lanchor="start", ldy=4)
    s.save(FIG / "contextmap.svg")


# ------------------------------------------------------------------ 2.1 MDA levels
@fig
def mda():
    s = SVG(1300, 640)
    rows = [
        ("CIM", "Обчислювально-незалежна модель", "blue",
         ["Бізнес-процеси, use case, Event Storming,", "єдина мова (глосарій), обмежені контексти"]),
        ("PIM", "Платформо-незалежна модель", "green",
         ["UML-класи агрегатів і подій, карта контекстів,", "діаграми послідовностей, контракти API/подій"]),
        ("PSM", "Платформо-залежна модель", "orange",
         ["FastAPI + Pydantic, PostgreSQL (asyncpg),", "RabbitMQ topic, Consul, Keycloak, Docker"]),
        ("Код", "Реалізація і розгортання", "purple",
         ["7 сервісів Python, OpenAPI 3.1 (генерується),", "docker-compose (23 контейнери), MCP-сервер"]),
    ]
    for i, (k, t, c, sub) in enumerate(rows):
        y = 30 + i * 150
        s.box(40, y, 170, 110, k, [], c, size=26)
        s.box(250, y, 520, 110, t, sub, c, size=17)
        if i < 3:
            s.arrow([(125, y + 110), (125, y + 150)], color=PAL[c][1], sw=2.5)
            s.arrow([(510, y + 110), (510, y + 150)], color=PAL[c][1], sw=2.5)
    trans = [
        ("CIM → PIM", ["кожен контекст → сервіс,", "агрегат → клас + таблиця,", "подія домену → тип повідомлення"]),
        ("PIM → PSM", ["клас → Pydantic-модель,", "операція → REST-ендпойнт,", "подія → routing key topic-обміну"]),
        ("PSM → Код", ["OpenAPI генерується з моделей,", "спільний модуль common/svc.py", "(outbox, inbox, discovery)"]),
    ]
    for i, (t, sub) in enumerate(trans):
        y = 100 + i * 150
        s.box(840, y, 420, 120, t, sub, "yellow", size=16)
        s.arrow([(770, 85 + i * 150 + 20), (840, y + 40)], color="#a16207", dash=True)
    s.save(FIG / "mda.svg")


# ------------------------------------------------------------------ 2.3 UML components
@fig
def components():
    s = SVG(1400, 900)
    s.box(40, 40, 230, 90, "Мобільний застосунок", ["пацієнт"], "white", stereo="client")
    s.box(40, 160, 230, 90, "Портал клініциста", ["браузер"], "white", stereo="client")
    s.box(40, 300, 230, 90, "MCP-сервер", ["ШІ-агенти (A2A)"], "pink", stereo="component", icon="component")
    s.box(390, 140, 250, 130, "API Gateway (BFF)", ["/api/*, /auth/*", "перевірка JWT, scopes"], "gray",
          stereo="component", icon="component")
    s.box(390, 20, 250, 80, "Keycloak", ["OIDC / JWKS"], "gray", stereo="component")
    svcs = [
        ("profile", 760, 30, "patient-profile", "/patients", "green"),
        ("wear", 760, 185, "wear-tracking", "/wear-sessions, /wear-days", "orange"),
        ("disc", 760, 340, "discomfort", "/discomfort", "orange"),
        ("rem", 760, 495, "reminder", "/reminders", "orange"),
        ("notif", 760, 650, "notification", "/notifications", "purple"),
        ("rep", 1100, 650, "reporting", "/reports/daily", "teal"),
    ]
    P = {}
    for k, x, y, t, api, c in svcs:
        s.box(x, y, 260, 110, t + "-service", [api, "БД: " + k + "_db"], c, size=15.5, stereo="component",
              icon="component")
        P[k] = (x, y)
    s.box(1100, 300, 250, 150, "RabbitMQ", ["topic exchange", "prosthesis.events", "черги + DLQ"], "yellow",
          stereo="component", size=16)
    s.box(1100, 60, 250, 120, "Consul", ["реєстр сервісів", "health checks"], "blue", stereo="component", size=16)

    def lollipop(x, y, label, left=True):
        # provided interface: circle on a stub
        s.add(f'<line x1="{x}" y1="{y}" x2="{x - 26 if left else x + 26}" y2="{y}" stroke="#334155" '
              f'stroke-width="1.8"/><circle cx="{x - 34 if left else x + 34}" cy="{y}" r="8" fill="#fff" '
              f'stroke="#334155" stroke-width="1.8"/>')
        s.text(x - 46 if left else x + 46, y - 12, label, size=12.5, anchor="end" if left else "start",
               color="#334155")

    for k, (x, y) in P.items():
        if k != "rep":
            lollipop(x, y + 55, "REST")
    # clients -> gateway
    for yy in (85, 205):
        s.arrow([(270, yy), (390, 205)], color="#334155", sw=1.6)
    s.text(330, 140, "HTTPS", size=13, color="#334155")
    s.arrow([(270, 345), (390, 250)], "HTTP + JWT", color="#be185d", sw=1.6, ldy=12)
    s.arrow([(515, 140), (515, 100)], "JWKS", color="#334155", sw=1.6, both=True, ldx=8, lanchor="start", ldy=4)
    # gateway -> services
    for k, (x, y) in P.items():
        if k == "rep":
            s.arrow([(640, 255), (700, 255), (700, 820), (1230, 820), (1230, 760)], color="#4338ca", sw=1.6)
        else:
            s.arrow([(640, 205 if k in ("profile", "wear") else 250), (700, 205 if k in ("profile", "wear") else 250),
                     (700, y + 55), (718, y + 55)], color="#4338ca", sw=1.6, head="open")
    s.text(705, 470, "маршрутизація", size=13, color="#4338ca", anchor="start")
    s.text(705, 488, "через Consul", size=13, color="#4338ca", anchor="start")
    # sync inter-service
    s.arrow([(1020, 220), (1060, 220), (1060, 100), (1020, 100)], "regimen", color="#4338ca", sw=1.6, dash=False,
            lpos=0.5, ldx=8, lanchor="start", ldy=4)
    s.arrow([(1020, 380), (1045, 380), (1045, 270), (1020, 270)], "active", color="#4338ca", sw=1.6, lpos=0.5,
            ldx=6, lanchor="start", ldy=4)
    # event bus
    for k in ("profile", "wear", "disc", "rem", "notif"):
        x, y = P[k]
        s.arrow([(1020, y + 80), (1100, 375)], color="#a16207", sw=1.4, dash=True, head="open", both=k in ("wear",
                "rem", "notif"))
    s.arrow([(1225, 450), (1225, 650)], "#", color="#a16207", sw=1.6, dash=True, head="open", ldx=8,
            lanchor="start", ldy=4)
    s.arrow([(1225, 300), (1225, 180)], "реєстрація", color="#4338ca", sw=1.4, dash=True, head="open", ldx=8,
            lanchor="start", ldy=4)
    s.text(40, 470, "Позначення:", size=14, anchor="start", weight="bold")
    s.arrow([(40, 500), (110, 500)], color="#4338ca", sw=1.6)
    s.text(120, 505, "синхронний REST", size=13.5, anchor="start")
    s.arrow([(40, 530), (110, 530)], color="#a16207", sw=1.6, dash=True, head="open")
    s.text(120, 535, "асинхронні події (AMQP)", size=13.5, anchor="start")
    s.add('<line x1="40" y1="560" x2="66" y2="560" stroke="#334155" stroke-width="1.8"/><circle cx="74" cy="560" '
          'r="8" fill="#fff" stroke="#334155" stroke-width="1.8"/>')
    s.text(120, 565, "наданий інтерфейс", size=13.5, anchor="start")
    s.save(FIG / "components.svg")


# ------------------------------------------------------------------ UML class helper
def uclass(s, x, y, w, name, attrs, ops=(), color="white", stereo=None, size=13.5):
    lh = size * 1.32
    head = (2 if stereo else 1) * lh + 12
    h = head + len(attrs) * lh + 12 + (len(ops) * lh + 10 if ops else 0)
    f, st = PAL[color]
    s.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{f}" stroke="{st}" stroke-width="2"/>')
    yy = y + lh
    if stereo:
        s.text(x + w / 2, yy, f"«{stereo}»", size=size - 1, color=st)
        yy += lh
    s.text(x + w / 2, yy, name, size=size + 1, weight="bold")
    yy = y + head
    s.add(f'<line x1="{x}" y1="{yy}" x2="{x + w}" y2="{yy}" stroke="{st}" stroke-width="1.5"/>')
    for a in attrs:
        yy += lh
        s.text(x + 9, yy - 3, a, size=size, anchor="start")
    yy += 12
    if ops:
        s.add(f'<line x1="{x}" y1="{yy - 4}" x2="{x + w}" y2="{yy - 4}" stroke="{st}" stroke-width="1.5"/>')
        for o in ops:
            yy += lh
            s.text(x + 9, yy - 5, o, size=size, anchor="start")
    return (x, y, w, h)


# ------------------------------------------------------------------ 2.4 PIM domain model
@fig
def pim():
    s = SVG(1400, 980)
    s.frame(20, 15, 440, 400, "Patient & Prosthesis Profile", "green")
    s.frame(480, 15, 440, 520, "Wear Tracking", "orange")
    s.frame(940, 15, 440, 400, "Break Reminders", "orange")
    s.frame(20, 435, 440, 520, "Discomfort Monitoring", "orange")
    s.frame(480, 555, 440, 400, "Notifications", "purple")
    s.frame(940, 435, 440, 520, "Reporting & Analytics", "teal")
    uclass(s, 45, 55, 390, "Patient", ["id: UUID", "fullName: String", "timezone: IANA zone",
                                        "clinicianId: String", "accountId: String"],
           ["register(): PatientRegistered"], "green", "aggregate root")
    uclass(s, 45, 265, 390, "WearRegimen", ["maxContinuousWearMin: 1..1440", "breakDurationMin: 1..240",
                                             "dailyTargetMin: 1..1440"], ["prescribe(): RegimenPrescribed"],
           "white", "value object")
    uclass(s, 505, 55, 390, "WearSession", ["id: UUID", "patientId: UUID", "prosthesisId: String",
                                             "status: Pending|Active|Completed|Cancelled", "startedAt, endedAt",
                                             "regimen: WearRegimen (знімок)"],
           ["start(), activate(), stop(), cancel()"], "orange", "aggregate root")
    uclass(s, 505, 330, 390, "StartWearSaga", ["sagaId: UUID", "state: STARTED|COMPLETED|", "        COMPENSATED",
                                                "deadline: DateTime", "log: List<SagaStep>"],
           [], "white", "process manager")
    uclass(s, 965, 55, 390, "Reminder", ["id: UUID", "sessionId: UUID", "kind: Break|DiscomfortBreak",
                                          "dueAt: DateTime", "status: Pending|Sent|", "        Acknowledged|Cancelled"],
           ["acknowledge()"], "orange", "aggregate root")
    uclass(s, 965, 320, 390, "BreakRule", ["break < maxContinuousWear"], [], "white", "domain service")
    uclass(s, 45, 475, 390, "DiscomfortEntry", ["id: UUID", "patientId, wearSessionId", "score: 1..10",
                                                 "location, type, note", "severity: mild|moderate|severe"],
           ["report(): DiscomfortReported"], "orange", "aggregate root")
    uclass(s, 45, 760, 390, "DiscomfortPolicy", ["HIGH_THRESHOLD = 7", "severity(score)"],
           ["isHigh(score): Boolean"], "white", "policy")
    uclass(s, 505, 595, 390, "Notification", ["id: UUID", "recipient: patient | clinician-of:{id}",
                                               "channel: push|email", "title, body, sentAt"], [], "purple",
           "entity")
    uclass(s, 965, 475, 390, "DailyReport", ["patientId, day, timezone", "totalWearMin, dailyTargetMin",
                                              "targetReachedPct", "sessionsStarted/Cancelled/Completed",
                                              "breakRemindersSent, acknowledged", "discomfort {count, avg, max}"],
           [], "teal", "read model")
    uclass(s, 965, 780, 390, "EventRecord", ["eventId, type, patientId", "occurredAt, data"], [], "white",
           "projection")
    # relations
    s.arrow([(240, 225), (240, 265)], color="#15803d", head="diamond", both=False)
    s.text(250, 250, "1   0..1", size=13, anchor="start")
    s.arrow([(700, 330), (700, 290)], "1 : 1", color="#c2410c", head="open", dash=True, ldx=10, lanchor="start",
            ldy=4)
    s.arrow([(1160, 320), (1160, 290)], color="#c2410c", dash=True, head="open")
    s.arrow([(240, 760), (240, 715)], "«use»", color="#c2410c", dash=True, head="open", ldx=8, lanchor="start",
            ldy=4)
    s.arrow([(1160, 780), (1160, 735)], "агрегує", color="#0f766e", dash=True, head="open", ldx=8,
            lanchor="start", ldy=4)
    # cross-context ID references (Shared ID)
    s.arrow([(505, 120), (435, 120)], "patientId", color="#64748b", dash=True, head="open", ldy=-8)
    s.arrow([(895, 120), (965, 120)], "sessionId", color="#64748b", dash=True, head="open", ldy=-8)
    s.arrow([(435, 520), (505, 200)], "wearSessionId", color="#64748b", dash=True, head="open", lpos=0.4, ldx=-4)
    s.text(700, 975 - 10, "Пунктирні стрілки між контекстами — посилання лише за ідентифікатором (Shared ID), "
                          "без спільних таблиць", size=13.5, color="#334155")
    s.h = 985
    s.save(FIG / "pim.svg")


# ------------------------------------------------------------------ 2.4 PSM wear-tracking
@fig
def psm():
    s = SVG(1400, 820)
    uclass(s, 30, 30, 400, "wear_tracking.app", ["svc: Service", "router: FastAPI"],
           ["POST /wear-sessions → 202", "GET /wear-sessions/active", "GET /wear-sessions/{id}",
            "POST /wear-sessions/{id}/stop", "GET /wear-days/{day}", "GET /sagas",
            "on_reply(reminder.scheduled)", "on_dlq(BreakRuleViolation)", "saga_watchdog()"],
           "orange", "FastAPI application")
    uclass(s, 30, 470, 400, "StartSessionIn", ["patientId: UUID", "prosthesisId: str | None",
                                               "source: str = 'app'"], [], "white", "Pydantic model")
    uclass(s, 30, 640, 400, "common.svc.Discovery", ["CACHE_TTL = 2 s"],
           ["register(), keep_registered()", "instances(name) → Consul", "call(name, method, path)"], "blue",
           "infrastructure")
    uclass(s, 520, 30, 380, "wear_sessions", ["id uuid PK", "patient_id uuid", "prosthesis text",
                                              "status text", "started_at, ended_at timestamptz",
                                              "regimen jsonb, source text", "cancel_reason text",
                                              "UNIQUE(patient_id) WHERE відкрита"], [], "gray", "table")
    uclass(s, 520, 330, 380, "sagas", ["id uuid PK", "session_id uuid FK", "state text",
                                       "deadline timestamptz", "reason text", "saga_log: step, at, details"], [], "gray", "table")
    uclass(s, 980, 30, 390, "outbox", ["id uuid PK (= eventId)", "routing_key text", "payload jsonb",
                                       "created_at, published_at", "attempts int"], [], "yellow", "table")
    uclass(s, 980, 300, 390, "inbox", ["message_id uuid PK", "routing_key, queue", "received_at, processed_by"], [], "yellow",
           "table")
    uclass(s, 980, 500, 390, "common.svc.Service", ["db: asyncpg.Pool", "bus: aio_pika", "discovery: Discovery"],
           ["outbox_add(conn, key, data)", "relay_loop() → publish", "consume(handler) + inbox dedup"], "blue",
           "infrastructure")
    s.arrow([(430, 200), (520, 160)], "INSERT/UPDATE", color="#334155", head="open", dash=True, ldy=-8)
    s.arrow([(430, 260), (520, 400)], "1 сесія — 1 сага", color="#334155", head="open", dash=True, ldy=-8)
    s.arrow([(900, 400), (900, 210), (980, 120)], None, color="#334155", head="open", dash=True)
    s.arrow([(430, 230), (980, 110)], "та сама транзакція", color="#a16207", head="open", dash=True, lpos=0.62,
            ldy=-8)
    s.arrow([(230, 470), (230, 440)], "«use»", color="#334155", head="open", dash=True, ldx=8, lanchor="start",
            ldy=4)
    s.arrow([(230, 640), (230, 615)], None, color="#334155", head="open", dash=True)
    s.arrow([(430, 700), (980, 600)], "успадковує інфраструктуру", color="#4338ca", head="open", dash=True,
            lpos=0.5, ldy=-8)
    s.arrow([(1175, 500), (1175, 390)], None, color="#a16207", head="open", dash=True)
    s.save(FIG / "psm.svg")


# ------------------------------------------------------------------ 2.5 infrastructure / deployment
@fig
def deploy():
    s = SVG(1460, 1000)
    s.frame(20, 20, 1420, 960, "docker-compose «prosthesis» · мережа backend · 23 контейнери", "gray", size=16)
    s.box(50, 70, 230, 80, "Клієнти", ["застосунок, портал, ШІ-агент"], "white")
    s.box(340, 70, 220, 80, "Keycloak :8180", ["realm prosthesis"], "gray")
    s.box(620, 70, 260, 80, "gateway :8000", ["BFF, JWT, /api/*"], "gray", icon="component")
    s.box(960, 70, 220, 80, "Consul :8500", ["discovery + health"], "blue")
    s.box(1220, 70, 190, 80, "MCP-сервер", ["FastMCP, :8090"], "pink")
    s.arrow([(280, 110), (340, 110)], color="#334155")
    s.arrow([(280, 130), (300, 130), (300, 170), (750, 170), (750, 150)], color="#334155")
    s.arrow([(1220, 130), (1200, 130), (1200, 170), (800, 170), (800, 150)], color="#be185d", dash=True)
    # service instances
    s.frame(50, 210, 1360, 330, "Прикладні сервіси (FastAPI, по N реплік, масштабування WEAR=3 PROFILE=2 ./deploy.sh)",
            "orange", size=15)
    items = [("patient-profile", "×2", "green"), ("wear-tracking", "×3", "orange"), ("discomfort", "×1", "orange"),
             ("reminder", "×1", "orange"), ("notification", "×1", "purple"), ("reporting", "×1", "teal")]
    for i, (n, r, c) in enumerate(items):
        x = 75 + i * 222
        for j in range(2 if r != "×1" else 1):
            s.rect(x + 8 * (1 - j), 262 + 8 * (1 - j), 200, 80, c, rx=8)
        s.box(x, 262, 200, 80, n, [r], c, size=15)
        s.cylinder(x + 40, 400, 120, 90, n.split("-")[0][:7] + "_db", ["PostgreSQL"], "gray", size=13.5)
        s.arrow([(x + 100, 342), (x + 100, 400)], color="#334155", sw=1.5)
    s.text(730, 525, "одна інстанція postgres:16, окрема БД на кожен сервіс (database-per-service) + incidents_db",
           size=13.5, color="#334155")
    # broker
    s.box(50, 580, 520, 100, "RabbitMQ :15672", ["exchange prosthesis.events (topic) · черги сервісів",
                                                 "DLX → *.dlq · outbox relay · inbox dedup"], "yellow", size=16)
    s.arrow([(310, 540), (310, 580)], "AMQP", color="#a16207", both=True, ldx=8, lanchor="start", ldy=4)
    s.arrow([(750, 150), (750, 210)], "HTTP → Consul RR", color="#334155", ldx=8, lanchor="start", ldy=4)
    s.arrow([(1070, 150), (1070, 210)], "register / health 5 s", color="#4338ca", both=True, dash=True, ldx=8,
            lanchor="start", ldy=4)
    # observability
    s.frame(620, 570, 790, 380, "Спостережуваність і AIOps", "teal", size=15)
    obs = [(650, 620, "Prometheus", ["метрики /metrics"]), (900, 620, "Grafana :3000", ["дашборди"]),
           (1150, 620, "Alertmanager", ["правила алертів"]), (650, 740, "Loki + Promtail", ["логи JSON"]),
           (900, 740, "Jaeger :16686", ["OTel трейси"]), (1150, 740, "n8n :5678", ["incident workflow"]),
           (900, 860, "Ollama", ["qwen2.5:3b"]), (1150, 860, "incident-tracker", ["тікети INC-*"])]
    for x, y, t, sub in obs:
        s.box(x, y, 230, 80, t, sub, "teal", size=15)
    s.arrow([(1265, 700), (1265, 740)], color="#0f766e")
    s.arrow([(1265, 820), (1265, 860)], color="#0f766e")
    s.arrow([(1150, 800), (1130, 800), (1130, 900)], color="#0f766e")
    s.arrow([(880, 660), (900, 660)], color="#0f766e")
    s.arrow([(880, 640), (1150, 640)], color="#0f766e", head=None, dash=True)
    s.box(50, 720, 520, 220, "Тестові та службові засоби", ["scripts/load.py — навантаження, p50/p99",
                                                            "scripts/reliability.py — відмови вузлів",
                                                            "scripts/incident_drill.py — сценарії AIOps",
                                                            "POST /chaos — ін'єкція відмов (токен)",
                                                            "Consul UI, RabbitMQ UI, Grafana, Jaeger"],
          "white", size=15.5)
    s.save(FIG / "deploy.svg")


# ------------------------------------------------------------------ sequence diagrams
GW = ("gw", "API Gateway", "gray", "box")
CON = ("con", "Consul", "blue", "box")
MQ = ("mq", "RabbitMQ", "yellow", "queue")


@fig
def seq_discovery():
    q = Seq([("wt", "wear-tracking\n(клієнт)", "orange", "box"), ("dc", "Discovery\n(common/svc)", "blue", "box"),
             CON, ("p1", "profile-1", "green", "box"), ("p2", "profile-2", "green", "box")], width=1300)
    q.note("p1", "p2", "старт інстансу: PUT /v1/agent/service/register\n(ID, Address, Port, Check HTTP /health 5 s)")
    q.msg("con", "p1", "GET /health (кожні 5 с)").msg("p1", "con", "200 OK", "return")
    q.msg("wt", "dc", "call(\"patient-profile-service\", GET, /patients/{id}/regimen)")
    q.alt("кеш старіший за 2 с", "opt")
    q.msg("dc", "con", "GET /v1/health/service/patient-profile-service?passing")
    q.msg("con", "dc", "[profile-1, profile-2]", "return")
    q.end()
    q.self_("dc", "round-robin: next(counter)")
    q.msg("dc", "p1", "GET /patients/{id}/regimen")
    q.alt("TransportError (вузол недоступний)", "alt")
    q.self_("dc", "скинути кеш; GET — ідемпотентний")
    q.msg("dc", "p2", "повтор на наступному інстансі")
    q.msg("p2", "dc", "200 regimen", "return")
    q.else_("ReadTimeout для POST")
    q.msg("dc", "wt", "504 (не повторюємо — запит міг виконатись)", "return")
    q.end()
    q.msg("dc", "wt", "відповідь", "return")
    q.render(FIG / "seq_discovery.svg")


@fig
def seq_bp1():
    q = Seq([("cl", "Клініцист", None, "actor"), GW, ("pp", "patient-profile", "green", "box"),
             ("db", "profile_db", "gray", "db"), MQ, ("rp", "reporting", "teal", "box")], width=1300)
    q.msg("cl", "gw", "POST /api/patients {fullName, timezone}")
    q.self_("gw", "JWT: scope profile.write,\nроль clinician")
    q.msg("gw", "pp", "POST /patients")
    q.msg("pp", "db", "BEGIN; INSERT patients; INSERT outbox; COMMIT")
    q.msg("pp", "gw", "201 {id}", "return").msg("gw", "cl", "201 Created", "return")
    q.msg("pp", "mq", "relay: profile.patient.registered", "async")
    q.msg("cl", "gw", "PUT /api/patients/{id}/regimen\n{maxContinuousWearMin:120, breakDurationMin:15, dailyTargetMin:480}")
    q.msg("gw", "pp", "PUT /patients/{id}/regimen")
    q.alt("валідація Pydantic не пройдена", "alt")
    q.msg("pp", "gw", "422 Unprocessable Entity", "return")
    q.else_("ok")
    q.msg("pp", "db", "UPSERT regimen + outbox")
    q.msg("pp", "gw", "200 regimen", "return")
    q.msg("pp", "mq", "profile.regimen.prescribed", "async")
    q.msg("mq", "rp", "доставка (підписка #)", "async")
    q.end()
    q.render(FIG / "seq_bp1.svg")


@fig
def seq_bp2():
    q = Seq([("pa", "Пацієнт", None, "actor"), GW, ("wt", "wear-tracking", "orange", "box"),
             ("pp", "patient-profile", "green", "box"), MQ, ("rm", "reminder", "orange", "box"),
             ("nt", "notification", "purple", "box")], width=1460)
    q.msg("pa", "gw", "POST /api/wear-sessions")
    q.msg("gw", "wt", "POST /wear-sessions")
    q.msg("wt", "pp", "GET /patients/{id}/regimen (Consul)")
    q.msg("pp", "wt", "200 regimen", "return")
    q.self_("wt", "TX: сесія Pending + сага STARTED\n(deadline) + outbox wear.session.started")
    q.msg("wt", "gw", "202 Accepted {sessionId, status: Pending}", "return")
    q.msg("gw", "pa", "202", "return")
    q.msg("wt", "mq", "wear.session.started {regimen, sagaId}", "async")
    q.msg("mq", "rm", "доставка", "async")
    q.alt("правило перерв виконується", "alt")
    q.self_("rm", "TX: inbox + Reminder Pending\n(dueAt = now + maxWear) + outbox")
    q.msg("rm", "mq", "reminder.scheduled", "async")
    q.msg("mq", "wt", "відповідь саги", "async")
    q.self_("wt", "сесія Active, сага COMPLETED")
    q.msg("wt", "mq", "wear.session.activated", "async")
    q.else_("BreakRuleViolation → DLQ  або  deadline минув (watchdog)")
    q.msg("mq", "wt", "wear.session.started.dlq", "async")
    q.self_("wt", "компенсація: Cancelled,\nсага COMPENSATED")
    q.msg("wt", "mq", "wear.session.cancelled", "async")
    q.msg("mq", "nt", "доставка", "async")
    q.msg("nt", "pa", "push: «Сесію скасовано»", "async")
    q.end()
    q.alt("настав dueAt (scheduler_loop, SKIP LOCKED)", "opt")
    q.msg("rm", "mq", "reminder.break.due", "async")
    q.msg("mq", "nt", "доставка", "async")
    q.msg("nt", "pa", "push: «Час зробити перерву 15 хв»", "async")
    q.end()
    q.render(FIG / "seq_bp2.svg")


@fig
def seq_bp3():
    q = Seq([("pa", "Пацієнт", None, "actor"), GW, ("dc", "discomfort", "orange", "box"),
             ("wt", "wear-tracking", "orange", "box"), MQ, ("rm", "reminder", "orange", "box"),
             ("nt", "notification", "purple", "box"), ("cl", "Клініцист", None, "actor")], width=1500)
    q.msg("pa", "gw", "POST /api/discomfort\n{score: 8, location: \"кукса\"}")
    q.msg("gw", "dc", "POST /discomfort")
    q.msg("dc", "wt", "GET /wear-sessions/active?patientId")
    q.msg("wt", "dc", "200 {id} | 404", "return")
    q.self_("dc", "severity = severe; TX: запис +\noutbox discomfort.reported")
    q.alt("score ≥ HIGH_THRESHOLD (7)", "opt")
    q.self_("dc", "outbox discomfort.high_detected")
    q.end()
    q.msg("dc", "gw", "201 {id, severity}", "return")
    q.msg("gw", "pa", "201", "return")
    q.msg("dc", "mq", "discomfort.reported / high_detected", "async")
    q.msg("mq", "rm", "high_detected", "async")
    q.self_("rm", "Reminder DiscomfortBreak (Sent)")
    q.msg("rm", "mq", "reminder.break.recommended", "async")
    q.msg("mq", "nt", "break.recommended, high_detected", "async")
    q.msg("nt", "pa", "push: «Зніміть протез, дискомфорт 8/10»", "async")
    q.msg("nt", "cl", "e-mail clinician-of:{id}", "async")
    q.render(FIG / "seq_bp3.svg")


@fig
def seq_bp4():
    q = Seq([("cl", "Клініцист", None, "actor"), GW, ("rp", "reporting", "teal", "box"),
             ("pp", "patient-profile", "green", "box"), ("db", "reporting_db", "gray", "db"), MQ], width=1260)
    q.note("rp", "mq", "фоново: черга reporting прив'язана з ключем «#» —\nкожна подія зберігається в events (inbox dedup)")
    q.msg("mq", "rp", "wear.session.ended {durationMin}", "async")
    q.msg("rp", "db", "INSERT events ON CONFLICT DO NOTHING")
    q.msg("cl", "gw", "GET /api/reports/daily?patientId&day")
    q.self_("gw", "scope reports.read + роль clinician")
    q.msg("gw", "rp", "GET /reports/daily")
    q.msg("rp", "pp", "GET /patients/{id} (timezone)")
    q.msg("pp", "rp", "200 {timezone: Europe/Kyiv}", "return")
    q.msg("rp", "db", "SELECT events за добу в поясі пацієнта")
    q.msg("rp", "db", "останній profile.regimen.prescribed")
    q.self_("rp", "агрегувати: хвилини носіння, % цілі,\nнагадування, дискомфорт avg/max")
    q.msg("rp", "gw", "200 DailyReport", "return")
    q.msg("gw", "cl", "200", "return")
    q.render(FIG / "seq_bp4.svg")


@fig
def seq_api_patient():
    q = Seq([("pa", "Застосунок\nпацієнта", None, "actor"), ("kc", "Keycloak", "gray", "box"), GW,
             ("api", "/api/* сервіси", "orange", "box")], width=1200)
    q.msg("pa", "gw", "GET /auth/login")
    q.msg("gw", "pa", "302 → Keycloak (PKCE, scope wear.write …)", "return")
    q.msg("pa", "kc", "логін пацієнта")
    q.msg("kc", "pa", "302 /auth/callback?code", "return")
    q.msg("pa", "gw", "GET /auth/callback?code")
    q.msg("gw", "kc", "POST /token (code + verifier)")
    q.msg("kc", "gw", "access_token (JWT)", "return")
    q.msg("gw", "pa", "Set-Cookie: сесія BFF", "return")
    q.msg("pa", "gw", "GET /api/patients/{id}/regimen")
    q.msg("gw", "api", "GET + Authorization: Bearer").msg("api", "pa", "200 regimen", "return")
    q.msg("pa", "gw", "POST /api/wear-sessions {patientId}")
    q.msg("gw", "api", "→ wear-tracking").msg("api", "pa", "202 {sessionId, Pending}", "return")
    q.msg("pa", "gw", "GET /api/wear-sessions/{id} (опитування)")
    q.msg("api", "pa", "200 {status: Active, saga.steps}", "return")
    q.msg("pa", "gw", "POST /api/reminders/{id}/ack")
    q.msg("api", "pa", "200 Acknowledged", "return")
    q.msg("pa", "gw", "POST /api/wear-sessions/{id}/stop")
    q.msg("api", "pa", "200 {status: Completed, durationMin}", "return")
    q.alt("чужий patientId або немає scope", "alt")
    q.msg("gw", "pa", "403 Forbidden (BOLA / scope)", "return")
    q.else_("немає / прострочений токен")
    q.msg("gw", "pa", "401 Unauthorized", "return")
    q.end()
    q.render(FIG / "seq_api_patient.svg")


@fig
def seq_mcp():
    q = Seq([("u", "Користувач", None, "actor"), ("ag", "ШІ-агент\n(LLM + MCP-клієнт)", "pink", "box"),
             ("ms", "MCP-сервер\n(FastMCP)", "pink", "box"), GW, ("api", "сервіси", "orange", "box")], width=1280)
    q.msg("u", "ag", "«Почни сесію для Іваненка і\nпокажи підсумок дня»")
    q.msg("ag", "ms", "initialize; tools/list, resources/list")
    q.msg("ms", "ag", "7 tools, 3 resources, 2 prompts", "return")
    q.msg("ag", "ms", "tools/call search_patients(name)")
    q.msg("ms", "gw", "GET /api/patients?name= (Bearer)")
    q.msg("gw", "api", "→ patient-profile")
    q.msg("api", "ms", "[{id, fullName}]", "return")
    q.msg("ms", "ag", "результат (readOnlyHint)", "return")
    q.msg("ag", "ms", "tools/call start_wear_session(patientId)")
    q.self_("ms", "guard(): дозвіл на запис,\nвалідація аргументів")
    q.msg("ms", "gw", "POST /api/wear-sessions")
    q.msg("api", "ms", "202 Pending", "return")
    q.msg("ag", "ms", "resources/read report://{id}/daily")
    q.msg("ms", "gw", "GET /api/reports/daily")
    q.msg("api", "ms", "DailyReport", "return")
    q.msg("ms", "ag", "JSON-ресурс", "return")
    q.msg("ag", "u", "текстовий підсумок дня", "return")
    q.render(FIG / "seq_mcp.svg")


if __name__ == "__main__":
    names = sys.argv[1:] or list(FIGS)
    for n in names:
        FIGS[n]()
        print("svg", n)
