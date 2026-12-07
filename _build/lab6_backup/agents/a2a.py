"""ЛР4, завдання 3: мінімальна реалізація протоколу A2A (Agent2Agent, специфікація 0.3).

  * Agent Card  – GET /.well-known/agent-card.json (опис агента, навички, транспорт, автентифікація)
  * JSON-RPC 2.0 – POST /  методи message/send, tasks/get, tasks/cancel
  * Task         – id, contextId, status{state, timestamp, message}, artifacts, history, kind="task"
Стани задачі: submitted -> working -> completed | failed | rejected | canceled.
"""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import datetime, timezone
from typing import Awaitable, Callable

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

A2A_TOKEN = os.getenv("A2A_TOKEN", "")
PROTOCOL_VERSION = "0.3.0"


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def text_message(role: str, text: str, context_id: str | None = None, task_id: str | None = None) -> dict:
    m = {"kind": "message", "messageId": str(uuid.uuid4()), "role": role, "parts": [{"kind": "text", "text": text}]}
    if context_id:
        m["contextId"] = context_id
    if task_id:
        m["taskId"] = task_id
    return m


def message_text(message: dict) -> str:
    return "\n".join(p.get("text", "") for p in message.get("parts", []) if p.get("kind") == "text")


# Обробник навичок: (текст запиту, task) -> (state, текст відповіді, data-артефакт)
Executor = Callable[[str, dict], Awaitable[tuple[str, str, dict | None]]]


def create_a2a_app(card: dict, executor: Executor) -> FastAPI:
    app = FastAPI(title=card["name"])
    tasks: dict[str, dict] = {}

    @app.get("/.well-known/agent-card.json")
    async def agent_card():
        return card

    def error(rid, code, msg):
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": msg}})

    @app.post("/")
    async def rpc(request: Request):
        if A2A_TOKEN and request.headers.get("authorization") != f"Bearer {A2A_TOKEN}":
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        body = await request.json()
        rid, method, params = body.get("id"), body.get("method"), body.get("params") or {}
        if method == "message/send":
            msg = params.get("message") or {}
            text = message_text(msg)
            if not text:
                return error(rid, -32602, "message must contain a text part")
            ctx = msg.get("contextId") or str(uuid.uuid4())
            task = {"kind": "task", "id": str(uuid.uuid4()), "contextId": ctx,
                    "status": {"state": "submitted", "timestamp": now()}, "history": [msg], "artifacts": []}
            tasks[task["id"]] = task
            task["status"] = {"state": "working", "timestamp": now()}
            try:
                state, answer, data = await executor(text, task)
            except Exception as e:  # помилка навички -> failed
                state, answer, data = "failed", f"помилка: {e}", None
            reply = text_message("agent", answer, ctx, task["id"])
            task["status"] = {"state": state, "timestamp": now(), "message": reply}
            task["history"].append(reply)
            parts = [{"kind": "text", "text": answer}] + ([{"kind": "data", "data": data}] if data else [])
            task["artifacts"] = [{"artifactId": str(uuid.uuid4()), "name": "result", "parts": parts}]
            return {"jsonrpc": "2.0", "id": rid, "result": task}
        if method == "tasks/get":
            t = tasks.get(params.get("id"))
            return {"jsonrpc": "2.0", "id": rid, "result": t} if t else error(rid, -32001, "Task not found")
        if method == "tasks/cancel":
            t = tasks.get(params.get("id"))
            if not t:
                return error(rid, -32001, "Task not found")
            return error(rid, -32002, "Task cannot be canceled (already finished)")
        return error(rid, -32601, f"Method not found: {method}")

    return app


class A2AClient:
    """Клієнт: discovery через Agent Card і виклик навички через message/send."""

    def __init__(self, base_url: str, token: str = A2A_TOKEN):
        self.base = base_url.rstrip("/")
        self.http = httpx.AsyncClient(timeout=600, headers={"Authorization": f"Bearer {token}"} if token else {})
        self.card: dict | None = None

    async def discover(self) -> dict:
        r = await self.http.get(f"{self.base}/.well-known/agent-card.json")
        r.raise_for_status()
        self.card = r.json()
        return self.card

    def has_skill(self, skill_id: str) -> bool:
        return any(s["id"] == skill_id for s in (self.card or {}).get("skills", []))

    async def send(self, text: str, context_id: str | None = None) -> dict:
        payload = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": "message/send",
                   "params": {"message": text_message("user", text, context_id)}}
        r = await self.http.post(self.card.get("url", self.base) if self.card else self.base, json=payload)
        r.raise_for_status()
        body = r.json()
        if "error" in body:
            raise RuntimeError(body["error"])
        return body["result"]


async def wait_for(url: str, attempts: int = 60) -> None:
    async with httpx.AsyncClient() as c:
        for _ in range(attempts):
            try:
                if (await c.get(url, timeout=3)).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(2)
