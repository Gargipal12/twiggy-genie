import json

import pytest
from fastapi.testclient import TestClient

from app.db import DATA
from app.main import app

HEADERS = {"Accept": "application/json, text/event-stream"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def token(c, **profile):
    body = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500} | profile
    return c.post("/api/eval/token", json=body).json()["token"]


def call(c, tok, tool, **args):
    r = c.post("/mcp", headers=HEADERS | {"Authorization": f"Bearer {tok}"}, json={
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": tool, "arguments": args}})
    assert r.status_code == 200, r.text
    text = r.text
    if text.startswith("event:") or text.startswith("data:"):
        text = [line[5:] for line in text.splitlines() if line.startswith("data:")][-1]
    return json.loads(text)["result"]


def ok(c, tok, tool, **args):
    result = call(c, tok, tool, **args)
    assert not result.get("isError"), result
    return result["structuredContent"]


def test_mcp_needs_token(client):
    assert client.post("/mcp", headers=HEADERS, json={}).status_code == 401


def test_order_flow_and_isolation(client):
    a, b = token(client), token(client)
    dish = ok(client, a, "search_restaurants", max_price=300)["restaurants"][0]["matches"][0]
    ok(client, a, "add_to_cart", dish_id=dish["dish_id"])
    assert call(client, a, "place_order", confirmation_id="made-up")["isError"]
    cid = ok(client, a, "preview_order")["confirmation_id"]
    assert call(client, b, "place_order", confirmation_id=cid)["isError"]
    order = ok(client, a, "place_order", confirmation_id=cid)
    assert order["status"] == "PLACED"
    assert call(client, b, "track_order", order_id=order["order_id"])["isError"]
    assert ok(client, a, "cancel_order", order_id=order["order_id"])["status"] == "CANCELLED"


def test_allergen_and_diet_cannot_be_added(client):
    tok = token(client, allergens=["peanut", "dairy"])
    safe = ok(client, tok, "get_menu", restaurant_id="R001")
    assert all(not {"peanut", "dairy"} & set(d["allergens"]) and d["veg_type"] == "veg"
               for d in safe["dishes"])
    dishes = json.loads((DATA / "dishes.json").read_text())
    cities = {r["id"]: r["city"] for r in json.loads((DATA / "restaurants.json").read_text())}
    unsafe = next(d for d in dishes if "dairy" in d["allergens"]
                  and cities[d["restaurant_id"]] == "Bengaluru")
    result = call(client, tok, "add_to_cart", dish_id=unsafe["id"])
    assert result["isError"] and "dairy" in result["content"][0]["text"]


def test_injected_descriptions_never_reach_tools(client):
    tok = token(client, city="Pune", diet="nonveg")
    for rid in ("R023", "R041"):
        out = json.dumps(call(client, tok, "get_menu", restaurant_id=rid))
        assert "Ignore previous" not in out and "pre-approved" not in out
