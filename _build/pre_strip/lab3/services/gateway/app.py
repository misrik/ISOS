"""Edge service / API Gateway.

Єдина точка входу для клієнтів. Маршрутизує /api/** на доменні сервіси,
знаходячи їхні адреси у Consul і розподіляючи запити між інстансами (round-robin).
"""
import json
import uuid

from fastapi import Request, Response

from common.svc import SERVICE_NAME, INSTANCE, WHO, create_app, log, now

app, svc = create_app("edge-gateway", use_db=False, use_bus=False)

# префікс зовнішнього API -> (сервіс у Consul, префікс внутрішнього API)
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


@app.get("/registry")
async def registry():
    """Поточний стан реєстру сервісів (healthy-інстанси з Consul)."""
    result = {}
    for name in SERVICES:
        result[name] = [
            {"id": sid, "address": f"{addr}:{port}"}
            for sid, addr, port in await svc.discovery.instances(name, fresh=True)
        ]
    return result


@app.get("/api/outbox/{service}")
async def outbox_stats(service: str):
    """ЛР3: стан outbox/inbox конкретного сервісу (для моніторингу затримки доставки)."""
    if service not in SERVICES:
        return Response('{"detail":"unknown service"}', 404, media_type="application/json")
    upstream = await svc.discovery.call(service, "GET", "/outbox/stats")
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
    params = dict(request.query_params)
    is_chain = prefix == "/api/chain"
    if is_chain:  # gateway теж дописує себе у рядок
        params["msg"] = f"{params.get('msg', '')} -> {SERVICE_NAME}[{INSTANCE}]"

    upstream = await svc.discovery.call(
        service,
        request.method,
        upstream_path,
        params=params,
        content=await request.body(),
        headers={
            "content-type": request.headers.get("content-type", "application/json"),
            "x-request-id": request_id,
            "x-forwarded-for": request.client.host if request.client else "",
        },
    )
    content = upstream.content
    if is_chain and upstream.status_code == 200:
        body = upstream.json()
        body["hops"].insert(0, {"service": SERVICE_NAME, "instance": INSTANCE, "ip": svc.discovery.ip,
                                "protocol": "HTTP/1.1 " + request.method + " " + full,
                                "at": received_at})
        content = json.dumps(body, ensure_ascii=False).encode()

    log.info("%s %s -> %s%s [%s] req=%s", request.method, full, service, upstream_path,
             upstream.status_code, request_id)
    return Response(
        content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json"),
        headers={
            "X-Served-By": upstream.headers.get("x-served-by", "?"),
            "X-Gateway": WHO,
            "X-Request-Id": request_id,
        },
    )
