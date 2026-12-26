# Architecture

    Web page ──> /api/chat ──> Genie agent ──(in-process MCP client)──┐
    Claude Desktop, Inspector ──(Streamable HTTP, bearer token)──> MCP tools
    REST /api/* ─────────────────────────────────────────────> service.py ──> database

`service.py` holds the commerce rules. REST, MCP and Genie all call it.

## Safety, enforced in code
- **Diet and allergens:** checked on search, menu, add, preview and again at order time.
  Unknown allergen words are rejected rather than ignored.
- **Confirmation id:** stored server-side with user, cart hash, total and expiry; consumed with
  one conditional UPDATE, so it works once. It is in code because a prompt can be ignored or manipulated.
- **The user's yes:** the id only proves a preview happened. Genie's model has no place_order tool;
  code places the order when the next message is a plain yes. External MCP clients handle their own confirmation.
- **Prompt injection:** restaurant descriptions are not returned by any tool or API.
- **Above Rs 2000:** needs `confirm_high_value`; Genie sets it only after a second yes.
  An external client's model could set it itself.

## Ask or act
The prompt tells the model to ask one question when the request is too vague, and otherwise to search,
fill the cart and preview. Code also reads "no <allergen>", "under <amount>" and "<n> minutes" from messages.
Genie's preview is blocked if it searched, or a cart change failed, without a later successful change,
so an old cart is not offered as the new choice.

## Choices and limits
- One cart holds one restaurant.
- ETA = dish prep time + straight-line distance at 20 km/h.
- A user's location is the centre of their city's restaurants.
- Closed means `is_open: false`; `open_hours` is not enforced.
- Search matches dish names and cuisine, not restaurant names.
- Order status is derived from elapsed time (`SIM_STEP_SECONDS`), so restarts lose nothing.
- Chat history and pending previews are in memory: run a single server process.
- No rate limiting on signup or the test-token endpoint.
