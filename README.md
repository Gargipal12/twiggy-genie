# Twiggy Genie

Food ordering from any MCP client, or from Twiggy's own web agent, Genie.

**Live:** https://twiggy-genie-hisw.onrender.com (free hosting: the first visit after a quiet spell can take about a minute)

## Get a test token

    curl -X POST https://twiggy-genie-hisw.onrender.com/api/eval/token \
      -H 'Content-Type: application/json' \
      -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'

## Connect over MCP

URL `https://twiggy-genie-hisw.onrender.com/mcp` (Streamable HTTP), header `Authorization: Bearer <token>`.
With MCP Inspector: run `npx @modelcontextprotocol/inspector`, choose Streamable HTTP, enter the URL and header.

Tools: search_restaurants, get_menu, add_to_cart, update_cart_item, view_cart, preview_order,
place_order, track_order, cancel_order, order_history.

## Run locally

    pip install -r requirements.txt
    export LLM_API_KEY=...   LLM_MODEL=...   # a model with tool calling
    uvicorn app.main:app --reload

SQLite is used unless `DATABASE_URL` (Postgres) is set. The default model endpoint is Gemini;
set `LLM_BASE_URL` for another OpenAI-compatible API.

## Tests and evals

    pip install pytest
    pytest -q
    python evals/run_evals.py      # needs LLM_API_KEY and LLM_MODEL; writes EVALS.md

## Eval results

Not run yet.

## Built with

Python, FastAPI, the official MCP Python SDK, SQLAlchemy, Postgres (Neon), Gemini, Render.
Written with AI assistance (Claude).
