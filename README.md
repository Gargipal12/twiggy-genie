# 🧞 Twiggy Genie

Order food from Twiggy's own chat agent or from any MCP-capable assistant, with diet, allergen and confirmation rules enforced by the backend.

**Live app:** https://twiggy-genie-hisw.onrender.com
**MCP endpoint:** `https://twiggy-genie-hisw.onrender.com/mcp`

> Free hosting sleeps when idle, so the first request can take about a minute.

## Try it
1. Open the live app and sign up with a diet, allergies, city and budget.
2. Type: `something spicy under 300, no peanuts`
3. Check the cart preview, then reply `yes`.

## Test login
Email `demo@twiggy.test`, password `twiggy-demo-1` (vegetarian, peanut allergy, Bengaluru).

## Feature status
| Item | Status |
|---|---|
| M1 Auth and profile | Done (profile editing is API only) |
| M2 Commerce API | Done (`open_hours` not enforced; `is_open` is) |
| M3 MCP server | Done |
| M4 Genie agent | Done; 24/30 on sample intents |
| M5 Guardrails | Done |
| M6 Evals | Done; single-turn, 30 intents |
| G1 Streaming and tool trace | Done |
| G2 Preference memory | Partial: order history tool only |
| G3 Live tracking in chat | Done (server-sent events) |
| Voice, Hinglish | Implemented, lightly tested |

## What's inside
| Piece | What it does |
|---|---|
| Commerce API | Restaurants, menus, carts, orders and an order-status simulator |
| MCP server | Streamable HTTP, one bearer token per user, typed tool schemas |
| Genie | Streaming chat agent using the same MCP tools, with tool trace and live cart |

    Web page ──> /api/chat ──> Genie agent ── MCP client ──┐
    MCP Inspector, Claude Desktop ── HTTP + token ──> MCP tools
    REST /api/* ──────────────────────────────────> service.py ──> database

More detail is in [ARCHITECTURE.md](ARCHITECTURE.md).

**Stack:** Python, FastAPI, official MCP Python SDK, SQLAlchemy, Postgres (Neon), Gemini, plain HTML and JavaScript, Render.

## Get a test token
`POST /api/eval/token` creates a fresh user with the given profile.

    curl -X POST https://twiggy-genie-hisw.onrender.com/api/eval/token \
      -H 'Content-Type: application/json' \
      -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

PowerShell:

    Invoke-RestMethod -Method Post -Uri "https://twiggy-genie-hisw.onrender.com/api/eval/token" -ContentType "application/json" -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`
- `allergens`: `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`
- `city`: Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune

## Connect over MCP
1. Run `npx @modelcontextprotocol/inspector`.
2. Add a Streamable HTTP server with the MCP endpoint above.
3. Add the header `Authorization: Bearer <token>`.
4. Connect and open Tools.

| Tool | Purpose |
|---|---|
| `search_restaurants` | Search open restaurants by dish, cuisine, price, rating, spice and delivery time |
| `get_menu` | Dishes at a restaurant that are safe for the user |
| `add_to_cart` | Add a dish |
| `update_cart_item` | Change quantity; 0 removes |
| `view_cart` | Show the cart |
| `preview_order` | Price the cart and return a confirmation id |
| `place_order` | Order, only with a valid confirmation id |
| `track_order` | Current status |
| `cancel_order` | Cancel before preparation starts |
| `order_history` | Recent orders |

## Guardrails, in code
- Dishes with the user's allergen or outside their diet are blocked at search, add, preview and order time.
- A confirmation id is tied to one user and one exact cart, expires in 5 minutes and works once.
- Genie's model has no `place_order` tool. Code places the order only after the user replies yes.
- Orders above Rs 2,000 need a second confirmation. An external MCP client is responsible for asking its own user.
- Restaurant descriptions, which contain prompt injections, are never returned by any tool or API.
- Closed restaurants cannot take orders. Each user sees only their own cart and orders.
- Passwords are hashed with scrypt; only token hashes are stored.

## Order lifecycle
`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, advancing every 30 seconds by default. The web page receives updates over server-sent events.

Delivery ETA = preparation time + straight-line distance at 20 km/h.

## REST API
All routes except sign-up, login and the test token need the bearer token.

| Route | Purpose |
|---|---|
| `POST /api/signup`, `POST /api/login` | Accounts |
| `GET`, `PUT /api/profile` | Address, diet, allergens, budget |
| `GET /api/restaurants`, `GET /api/restaurants/{id}/menu` | Search and menus |
| `GET`, `PUT /api/cart` | Cart |
| `POST /api/orders/preview`, `POST /api/orders` | Preview and place |
| `GET /api/orders`, `GET`, `DELETE /api/orders/{id}` | History, tracking, cancelling |
| `GET /api/orders/{id}/events` | Live status |

## Run locally
    pip install -r requirements.txt
    export LLM_API_KEY=...  LLM_MODEL=gemini-3.5-flash-lite
    uvicorn app.main:app --reload

On PowerShell use `$env:LLM_API_KEY="..."`. Then open http://localhost:8000.

| Variable | Meaning | Default |
|---|---|---|
| `LLM_API_KEY`, `LLM_MODEL` | Model access for Genie | required for chat |
| `LLM_BASE_URL` | Other OpenAI-compatible provider | Gemini |
| `DATABASE_URL` | Postgres connection | local SQLite |
| `SIM_STEP_SECONDS` | Seconds per order status | 30 |

## Tests
    pip install pytest
    pytest -q

14 tests passed at the last run, covering safety rules, the API and MCP layer, and agent confirmation.

## Evals
    python evals/run_evals.py 30     # optional: PRICE_IN, PRICE_OUT, EVAL_DELAY

First 30 of the 40 sample intents, `gemini-3.5-flash-lite`. Details in [EVALS.md](EVALS.md).

| Metric | Value |
|---|---|
| Task success | 24/30 |
| Constraint violations | 0 |
| Average tool calls | 2.8 |
| Median latency | 7.7 s |
| Tokens in / out | 194660 / 2336 |
| Cost at $0.30 / $2.50 per million tokens | $0.0642 |

**Failures** (no preview was produced; replies are not recorded):
- **5, 15, 29:** biryani in Pune or Delhi, where the dataset has none.
- **20:** a dessert under Rs 150 in Mumbai; no matching dish was found.
- **6:** "Spice House 7" in Bengaluru was not found in the data.
- **2:** a light Jain lunch in Mumbai. Jain dishes exist, so this is a real miss.

## Extras
Streaming replies with tool trace, order history, live status, voice input and spoken replies (supported browsers) and Hinglish prompting. Voice and Hinglish have not been thoroughly tested.

## Limitations
- One cart holds one restaurant.
- Search matches dish names and cuisine, not restaurant names.
- Delivery location is the centre of the user's city; `open_hours` is not enforced.
- Chat memory is in the server process and resets on restart.
- No rate limiting on sign-up or the test-token route.

## Project structure
    app/       API, MCP server, agent, commerce rules, guardrails
    static/    Web interface
    data/      Restaurants, dishes, sample intents
    evals/     Eval script
    tests/     Automated tests

## AI usage log
| Date | Tool | Used for |
|---|---|---|
| 27 Dec | Claude | Initial backend, MCP server, agent, web page, tests and docs |
| 27 Dec | Claude | Fixes: model retries, spice rule, old-cart previews, Hinglish allergens |
| 27 Dec | Gemini | The model that runs Genie |
