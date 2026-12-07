"""ЛР4, завдання 1: LLM-клієнт до REST API (function calling) з guardrails.

  python -m agents.fc_client "Який режим носіння у пацієнта Іваненко Олег?"
  python -m agents.fc_client --budget 1500 "..."       # Level 1: бюджет токенів
"""
import argparse

from agents.core import LLM_MODEL, ProsthesisAPI, TokenBudget, ToolAgent, build_tools


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt")
    ap.add_argument("--budget", type=int, default=8000, help="макс. токенів на запуск")
    ap.add_argument("--max-steps", type=int, default=8)
    ap.add_argument("--max-completion", type=int, default=500)
    a = ap.parse_args()
    agent = ToolAgent(build_tools(ProsthesisAPI()), name="fc-client")
    print(f"Модель: {LLM_MODEL};  інструменти: {', '.join(agent.tools)}")
    print(f"Користувач: {a.prompt}\n")
    run = agent.run(a.prompt, TokenBudget(max_total_tokens=a.budget, max_steps=a.max_steps,
                                          max_completion_tokens=a.max_completion))
    b = run.budget
    print(f"\nВідповідь: {run.answer}")
    print(f"Токени: prompt={b.used_prompt}, completion={b.used_completion}, разом={b.used} "
          f"(ліміт {b.max_total_tokens}); кроків LLM: {b.steps}"
          + (f"; зупинено: {run.stopped_by}" if run.stopped_by else ""))


if __name__ == "__main__":
    main()
