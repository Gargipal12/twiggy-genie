"""Agent rules with a scripted fake model: no API key needed."""
import asyncio

from app import agent, service
from app.db import SessionLocal, User, init_db
from app.main import Profile, make_user


def fake(*steps):
    queue = list(steps)

    async def llm(messages, tools):
        assert all(t["function"]["name"] != "place_order" for t in tools)
        name, args = queue.pop(0)
        calls = [{"id": f"c{len(queue)}", "type": "function",
                  "function": {"name": name, "arguments": args}}]
        yield "message", ({"role": "assistant", "content": "", "tool_calls": calls}, {})
    return llm


def turn(user_id, session, message, llm=None):
    async def go():
        return [e async for e in agent.chat(user_id, session, message, llm)]
    return asyncio.run(go())


def test_order_needs_yes_twice_above_2000():
    init_db()
    with SessionLocal() as s:
        uid = make_user(s, Profile(diet="veg", city="Pune"), "a@test.local", "x" * 12).id
        s.commit()
        dish = service.search(s, s.get(User, uid)).restaurants[0].matches[0]
    qty = 2000 // dish.price + 1
    session = agent.Session()
    turn(uid, session, "order lots", fake(
        ("add_to_cart", f'{{"dish_id":"{dish.dish_id}","quantity":{qty}}}'),
        ("preview_order", "{}")))
    assert session.pending["high"]
    assert not any(e["type"] == "order" for e in turn(uid, session, "yes"))
    assert any(e["type"] == "order" for e in turn(uid, session, "yes"))


def test_request_allergens_and_cap_are_read_by_code():
    assert agent.mentioned_allergens("no peanuts please") == {"peanut"}
    assert agent.mentioned_allergens("egg fried rice please") == set()
    assert agent.CAP.search("under ₹300 in 30 minutes").group(1) == "300"
    assert not agent.CAP.search("within 30 minutes")
    assert not agent.YES.fullmatch("yes but remove the paneer")


def test_hinglish_allergens_are_read_by_code():
    assert agent.mentioned_allergens("moongphali mat daalna") == {"peanut"}
    assert agent.mentioned_allergens("bina doodh ka kuch") == {"dairy"}
    assert agent.mentioned_allergens("anda biryani chahiye") == set()
