"""FastAPI app: REST API, MCP endpoint at /mcp and the web page."""
import asyncio
import json
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import agent, auth, service
from .db import SessionLocal, User, init_db
from .guardrails import normalize
from .mcp_server import current_user_id, mcp

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
STATIC = Path(__file__).resolve().parent.parent / "static"


class Profile(BaseModel):
    diet: Diet = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int = Field(500, gt=0)
    address: str | None = None


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)


class Signup(Credentials, Profile):
    pass


class CartChange(BaseModel):
    dish_id: str
    quantity: int
    avoid_allergens: list[str] = []


class Place(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    # Every request needs a bearer token, which browsers never attach by themselves.
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)


class MCPAuth:
    """Resolve the bearer token before any MCP message is read."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/mcp"):
            return await self.inner(scope, receive, send)
        header = dict(scope["headers"]).get(b"authorization", b"").decode()
        scheme, _, token = header.partition(" ")
        with SessionLocal() as s:
            user = auth.user_for_token(s, token) if scheme.lower() == "bearer" else None
        if user is None:
            response = JSONResponse({"error": "missing or invalid bearer token"}, 401,
                                    {"WWW-Authenticate": "Bearer"})
            return await response(scope, receive, send)
        reset = current_user_id.set(user.id)
        try:
            await self.inner(scope, receive, send)
        finally:
            current_user_id.reset(reset)


app.add_middleware(MCPAuth)


def db():
    with SessionLocal() as s:
        yield s
        s.commit()


def me(authorization: str = Header(""), s=Depends(db, scope="function")) -> User:
    scheme, _, token = authorization.partition(" ")
    user = auth.user_for_token(s, token) if scheme.lower() == "bearer" else None
    if user is None:
        raise HTTPException(401, "missing or invalid bearer token")
    return user


@app.exception_handler(ValueError)
async def rule_broken(_, error: ValueError):
    return JSONResponse({"detail": str(error)}, 400)


def make_user(s, profile: Profile, email: str, password: str) -> User:
    city, lat, lng = service.city_centre(s, profile.city)
    user = User(id="U" + secrets.token_hex(8), email=email,
                password_hash=auth.hash_password(password), diet=profile.diet,
                allergens=sorted(normalize(profile.allergens)), city=city,
                address=profile.address or f"Central {city}", lat=lat, lng=lng,
                budget=profile.budget)
    s.add(user)
    s.flush()
    return user


@app.post("/api/eval/token")
def eval_token(profile: Profile, s=Depends(db, scope="function")):
    user = make_user(s, profile, f"eval-{secrets.token_hex(8)}@test.local",
                     secrets.token_urlsafe(16))
    return {"token": auth.issue_token(s, user.id)}


@app.post("/api/signup")
def signup(body: Signup, s=Depends(db, scope="function")):
    email = body.email.strip().lower()
    if s.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "email already registered")
    user = make_user(s, body, email, body.password)
    return {"token": auth.issue_token(s, user.id)}


@app.post("/api/login")
def login(body: Credentials, s=Depends(db, scope="function")):
    user = s.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user is None or not auth.check_password(body.password, user.password_hash):
        raise HTTPException(401, "wrong email or password")
    return {"token": auth.issue_token(s, user.id)}


def profile_out(u: User) -> dict:
    return {k: getattr(u, k) for k in ("email", "diet", "allergens", "city", "address", "budget")}


@app.get("/api/profile")
def get_profile(user=Depends(me)):
    return profile_out(user)


@app.put("/api/profile")
def put_profile(body: Profile, user=Depends(me), s=Depends(db, scope="function")):
    user.city, user.lat, user.lng = service.city_centre(s, body.city)
    user.diet, user.budget = body.diet, body.budget
    user.allergens = sorted(normalize(body.allergens))
    user.address = body.address or f"Central {user.city}"
    return profile_out(user)


@app.get("/api/restaurants")
def restaurants(query: str | None = None, cuisine: str | None = None, veg_only: bool = False,
                max_price: int | None = None, min_rating: float | None = None,
                max_eta_minutes: int | None = None, limit: int = 10,
                user=Depends(me), s=Depends(db, scope="function")):
    return service.search(s, user, query, cuisine, veg_only, max_price, min_rating,
                          max_eta_minutes, limit=limit)


@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, user=Depends(me), s=Depends(db, scope="function")):
    return service.menu(s, user, restaurant_id)


@app.get("/api/cart")
def get_cart(user=Depends(me), s=Depends(db, scope="function")):
    return service.view_cart(s, user)


@app.put("/api/cart")
def put_cart(body: CartChange, user=Depends(me), s=Depends(db, scope="function")):
    return service.set_cart_item(s, user, body.dish_id, body.quantity, body.avoid_allergens)


@app.post("/api/orders/preview")
def preview(user=Depends(me), s=Depends(db, scope="function")):
    return service.preview_order(s, user)


@app.post("/api/orders")
def place(body: Place, user=Depends(me), s=Depends(db, scope="function")):
    return service.place_order(s, user, body.confirmation_id, body.confirm_high_value)


@app.get("/api/orders")
def orders(user=Depends(me), s=Depends(db, scope="function")):
    return service.history(s, user)


@app.get("/api/orders/{order_id}")
def order(order_id: str, user=Depends(me), s=Depends(db, scope="function")):
    return service.track_order(s, user, order_id)


@app.delete("/api/orders/{order_id}")
def cancel(order_id: str, user=Depends(me), s=Depends(db, scope="function")):
    return service.cancel_order(s, user, order_id)


@app.get("/api/orders/{order_id}/events")
def events(order_id: str, user=Depends(me), s=Depends(db, scope="function")):
    service.track_order(s, user, order_id)  # ownership check before streaming

    async def stream():
        last = None
        while True:
            with SessionLocal() as session:
                current = service.track_order(session, user, order_id)
            if current.status != last:
                last = current.status
                yield f"data: {json.dumps(current.model_dump())}\n\n"
            if last in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream")


sessions: dict[str, agent.Session] = {}  # chat memory; reset on restart


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@app.post("/api/chat")
async def chat(body: Message, user=Depends(me, scope="function")):
    session = sessions.setdefault(user.id, agent.Session())

    async def stream():
        try:
            async for event in agent.chat(user.id, session, body.message):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as e:
            logging.exception("chat failed")
            while isinstance(e, ExceptionGroup):  # the MCP client wraps errors
                e = e.exceptions[0]
            text = str(e) if isinstance(e, RuntimeError) else "Something went wrong."
            if isinstance(e, httpx.TimeoutException):
                text = "The AI model took too long to reply. Please send your message again."
            yield f"data: {json.dumps({'type': 'error', 'text': text})}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


@app.get("/")
def index():
    page = STATIC / "index.html"
    return FileResponse(page) if page.exists() else {"status": "ok"}


app.mount("/", mcp_app)
