import argparse

from agents.core import LLM_MODEL, ProsthesisAPI, TokenBudget, ToolAgent, build_tools


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prompt")
    ap.add_argument("--budget", type=int, default=12000, help="max tokens per run")
    ap.add_argument("--max-steps", type=int, default=10)
    ap.add_argument("--max-completion", type=int, default=500)
    a = ap.parse_args()
    agent = ToolAgent(build_tools(ProsthesisAPI()), name="fc-client")
    print(f"Model: {LLM_MODEL};  tools: {', '.join(agent.tools)}")
    print(f"User: {a.prompt}\n")
    run = agent.run(a.prompt, TokenBudget(max_total_tokens=a.budget, max_steps=a.max_steps,
                                          max_completion_tokens=a.max_completion))
    b = run.budget
    print(f"\nAnswer: {run.answer}")
    print("Changes made (from tool results): " + ("; ".join(run.actions) or "none"))
    print(f"Tokens: prompt={b.used_prompt}, completion={b.used_completion}, total={b.used} "
          f"(limit {b.max_total_tokens}); LLM steps: {b.steps}"
          + (f"; stopped by: {run.stopped_by}" if run.stopped_by else ""))


if __name__ == "__main__":
    main()
