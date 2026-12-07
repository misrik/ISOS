"""ЛР4: MCP-хост – LLM-агент, який отримує інструменти не з коду, а від MCP-сервера.

  python -m agents.mcp_host "Підсумуй день пацієнта Іваненко Олег"
Хост підключається до MCP-сервера (Streamable HTTP), робить tools/list, перетворює схеми MCP на
function calling для LLM і виконує tools/call за рішенням моделі. Guardrails ті самі (core.py).
"""
import asyncio
import json
import sys
import time

from openai import OpenAI

from agents.core import (LLM_API_KEY, LLM_BASE_URL, LLM_MODEL, SYSTEM_PROMPT, GuardrailError, TokenBudget,
                         screen_user_input)
from agents.mcp_client_test import connect, text


async def main(prompt: str):
    llm = OpenAI(base_url=LLM_BASE_URL, api_key=LLM_API_KEY, timeout=300)
    budget = TokenBudget(max_total_tokens=10000)
    screen_user_input(prompt)
    async with connect() as mcp:
        tools = (await mcp.list_tools()).tools
        specs = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                   "parameters": t.input_schema}} for t in tools]
        print(f"MCP: отримано {len(specs)} інструментів від сервера; модель {LLM_MODEL}\nКористувач: {prompt}\n")
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]
        while True:
            try:
                budget.check_before_call(messages)
            except GuardrailError as e:
                print(f"[guardrail] {e}")
                return
            t0 = time.time()
            resp = llm.chat.completions.create(model=LLM_MODEL, messages=messages, tools=specs,
                                               temperature=0, max_tokens=budget.max_completion_tokens)
            budget.add(resp.usage)
            msg = resp.choices[0].message
            print(f"[LLM #{budget.steps}] {time.time() - t0:.1f} с, токенів разом {budget.used}")
            if not msg.tool_calls:
                print(f"\nВідповідь: {msg.content}")
                return
            messages.append({"role": "assistant", "content": msg.content or "",
                             "tool_calls": [tc.model_dump() for tc in msg.tool_calls]})
            for tc in msg.tool_calls:
                args = json.loads(tc.function.arguments or "{}")
                res = await mcp.call_tool(tc.function.name, args)
                body = text(res)
                print(f"  -> MCP tools/call {tc.function.name}({tc.function.arguments})"
                      f"\n     <- {'ERROR ' if res.is_error else ''}{body[:200]}")
                messages.append({"role": "tool", "tool_call_id": tc.id,
                                 "content": f"<tool_result untrusted=\"true\">{body[:1500]}</tool_result>"})


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
