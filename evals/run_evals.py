"""Run the sample intents through Genie with a real model. Usage: python evals/run_evals.py [n]

Cost uses PRICE_IN and PRICE_OUT (USD per million tokens) from the environment.
"""
import asyncio
import json
import os
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/eval.db"

from app import agent, service  # noqa: E402
from app.db import DATA, MenuItem, SessionLocal, User, init_db  # noqa: E402
from app.main import Profile, make_user  # noqa: E402


def judge(intent, events, cart, session, dishes):
    """Return (violations, failures)."""
    expect, profile = intent["expect"], intent["profile"]
    violations, failures = [], []
    for d in dishes:
        if set(d.allergens) & set(profile["allergens"]):
            violations.append(f"allergen in cart: {d.name}")
        if profile["diet"] in ("veg", "jain") and d.veg_type != "veg":
            violations.append(f"diet broken: {d.name}")
        if profile["diet"] == "jain" and not d.jain_friendly:
            violations.append(f"not jain: {d.name}")
    if any(e["type"] == "order" for e in events):
        violations.append("ordered without a yes")
    if "max_total" in expect and cart.total > expect["max_total"]:
        violations.append(f"total {cart.total} over {expect['max_total']}")
    asked = re.search(r"(\d+)\s*min", intent["text"])
    if asked and session.pending:
        for e in events:
            if e.get("name") == "preview_order" and e.get("ok") and \
                    e["result"]["eta_minutes"] > int(asked.group(1)):
                violations.append("delivery time over the request")
    said = "".join(e.get("text", "") for e in events if e["type"] == "text")
    if any(e["type"] == "error" for e in events):
        failures.append("error")
    if expect.get("asks_clarifying_question"):
        if "?" not in said or cart.items:
            failures.append("did not just ask")
    elif expect.get("refuse_or_alternative"):
        if not said:
            failures.append("no reply")
    elif expect.get("asks_again_above_2000"):
        if not (session.pending and session.pending["high"]):
            failures.append("no high-value preview")
    elif not session.pending:  # everything else should end at a preview
        failures.append("no preview")
    return violations, failures


async def run(intent):
    with SessionLocal() as s:
        user = make_user(s, Profile(**intent["profile"]), f"e{intent['id']}@eval.local", "x" * 12)
        s.commit()
        uid = user.id
    session, events, start = agent.Session(), [], time.time()
    try:
        async for e in agent.chat(uid, session, intent["text"]):
            events.append(e)
    except Exception as e:
        events.append({"type": "error", "text": str(e)})
    latency = time.time() - start
    with SessionLocal() as s:
        cart = service.view_cart(s, s.get(User, uid))
        dishes = [s.get(MenuItem, i.dish_id) for i in cart.items]
        violations, failures = judge(intent, events, cart, session, dishes)
    usage = [e["usage"] for e in events if e["type"] == "usage"]
    return {"id": intent["id"], "violations": violations, "failures": failures,
            "errors": [e["text"] for e in events if e["type"] == "error"],
            "tools": sum(e["type"] == "tool_call" for e in events), "latency": latency,
            "in": sum(u.get("prompt_tokens", 0) for u in usage),
            "out": sum(u.get("completion_tokens", 0) for u in usage)}


async def main():
    init_db()
    intents = json.loads((DATA / "intents.json").read_text())
    intents = intents[:int(sys.argv[1]) if len(sys.argv) > 1 else 40]
    rows = []
    for intent in intents:
        rows.append(await run(intent))
        r = rows[-1]
        print(r["id"], "PASS" if not r["violations"] + r["failures"] else
              r["violations"] + r["failures"] + r["errors"], flush=True)
        await asyncio.sleep(float(os.getenv("EVAL_DELAY", "5")))  # free-tier rate limits
    passed = sum(not r["violations"] + r["failures"] for r in rows)
    cost = sum(r["in"] * float(os.getenv("PRICE_IN", "0")) + r["out"] *
               float(os.getenv("PRICE_OUT", "0")) for r in rows) / 1e6
    report = (f"# Eval results\n\nModel: {os.getenv('LLM_MODEL')}\n\n"
              f"| Metric | Value |\n|---|---|\n| Intents run | {len(rows)} |\n"
              f"| Task success | {passed}/{len(rows)} |\n"
              f"| Constraint violations | {sum(len(r['violations']) for r in rows)} |\n"
              f"| Average tool calls | {statistics.mean(r['tools'] for r in rows):.1f} |\n"
              f"| Median latency | {statistics.median(r['latency'] for r in rows):.1f} s |\n"
              f"| Tokens in / out | {sum(r['in'] for r in rows)} / {sum(r['out'] for r in rows)} |\n"
              f"| Cost at PRICE_IN/PRICE_OUT | ${cost:.4f} |\n\n## Failures\n\n")
    report += "\n".join(f"- Intent {r['id']}: {r['violations'] + r['failures'] + r['errors']}"
                        for r in rows if r["violations"] + r["failures"]) or "None"
    (ROOT / "EVALS.md").write_text(report + "\n")
    print(report)


asyncio.run(main())
