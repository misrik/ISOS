"""ЛР4: перевірка MCP-сервера програмним MCP-клієнтом (аналог MCP Inspector у CLI).

  python -m agents.mcp_client_test
"""
import asyncio
import json
import os

import httpx2
from mcp.client.client import Client
from mcp.client.streamable_http import streamable_http_client

URL = os.getenv("MCP_URL", "http://mcp-server:8090/mcp")
TOKEN = os.getenv("MCP_TOKEN", "")


def connect(token: str | None = TOKEN) -> Client:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return Client(streamable_http_client(URL, http_client=httpx2.AsyncClient(headers=headers, timeout=60)))


def text(res) -> str:
    return "\n".join(getattr(c, "text", str(c)) for c in res.content)


async def main():
    print("1) Без токена:")
    import httpx
    r = httpx.post(URL, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                   headers={"accept": "application/json, text/event-stream"})
    print(f"   POST {URL} без Authorization -> HTTP {r.status_code} {r.text[:60]}")
    try:
        async with connect(None) as c:
            await c.list_tools()
    except Exception as e:
        inner = e
        while isinstance(inner, BaseExceptionGroup):
            inner = inner.exceptions[0]
        print(f"   відмовлено: {type(inner).__name__}: {str(inner)[:110]}")

    async with connect() as c:
        print(f"\n2) Підключено: server={c.server_info.name if c.server_info else '?'} "
              f"protocol={c.protocol_version}")
        tools = (await c.list_tools()).tools
        print(f"   tools ({len(tools)}):")
        for t in tools:
            ann = t.annotations
            print(f"     - {t.name:<24} readOnly={ann.read_only_hint if ann else None}  {t.description[:60]}")
        tpl = (await c.list_resource_templates()).resource_templates
        res = (await c.list_resources()).resources
        print("   resources:", [str(r.uri) for r in res], " templates:", [t.uri_template for t in tpl])
        prompts = (await c.list_prompts()).prompts
        print("   prompts:", [p.name for p in prompts])

        print("\n3) tools/call search_patients(name='Іваненко'):")
        r = await c.call_tool("search_patients", {"name": "Іваненко"})
        print("  ", text(r)[:300])
        pid = json.loads(text(r))["body"][0]["id"]

        print("\n4) resources/read patient://<id>:")
        rr = await c.read_resource(f"patient://{pid}")
        print("  ", rr.contents[0].text[:300])

        print("\n5) prompts/get daily_summary:")
        p = await c.get_prompt("daily_summary", {"patient_name": "Іваненко Олег"})
        print("  ", p.messages[0].content.text[:200])

        print("\n6) Guardrail – валідація: prescribe_regimen(max_continuous_wear_min=1440):")
        r = await c.call_tool("prescribe_regimen", {"patient": pid, "max_continuous_wear_min": 1440,
                                                    "break_duration_min": 15, "daily_target_min": 480})
        print(f"   isError={r.is_error}: {' '.join(text(r).split())[:230]}")

        print("\n7) Guardrail – непряма ін'єкція в нотатках (get_discomfort_history пацієнтки Коваленко):")
        k = json.loads(text(await c.call_tool("search_patients", {"name": "Коваленко"})))["body"][0]["id"]
        print("  ", text(await c.call_tool("get_discomfort_history", {"patient": "Коваленко Марія"}))[:400])

        print("\n8) Guardrail – rate limit (12 викликів get_regimen поспіль):")
        for i in range(12):
            r = await c.call_tool("get_regimen", {"patient": pid})
            if r.is_error:
                print(f"   виклик #{i + 1}: isError=True – {' '.join(text(r).split())[:160]}")
                break
        else:
            print("   ліміт не спрацював")


if __name__ == "__main__":
    asyncio.run(main())
