"""All commerce rules. REST, MCP and Genie call these functions, so none can skip a check."""
import math
import os
import secrets
import time

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import confirmation
from .db import CartItem, MenuItem, Order, Restaurant, User
from .guardrails import Dish, normalize, violations
from .schemas import (CartLine, CartOut, DishOut, HistoryOut, MenuOut, OrderOut, PreviewOut,
                      RestaurantOut, SearchOut)

STATUSES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
CITY_ALIASES = {"bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi",
                "madras": "Chennai", "poona": "Pune"}
SPEED_KMPH = 20
MAX_QUANTITY = 50


class CommerceError(ValueError):
    """A rule was broken. The message is safe to show to the user."""


def city_centre(s: Session, city: str) -> tuple[str, float, float]:
    name = CITY_ALIASES.get(city.strip().lower(), city.strip().title())
    lat, lng = s.execute(select(func.avg(Restaurant.lat), func.avg(Restaurant.lng))
                         .where(Restaurant.city == name)).one()
    if lat is None:
        raise CommerceError(f"Twiggy does not deliver in {city}")
    return name, lat, lng


def travel_minutes(user: User, r: Restaurant) -> int:
    dlat, dlng = math.radians(r.lat - user.lat), math.radians(r.lng - user.lng)
    a = (math.sin(dlat / 2) ** 2 + math.cos(math.radians(user.lat))
         * math.cos(math.radians(r.lat)) * math.sin(dlng / 2) ** 2)
    km = 2 * 6371 * math.asin(math.sqrt(a))
    return math.ceil(km / SPEED_KMPH * 60)


def _problems(user: User, d: MenuItem, avoid: list[str]) -> list[str]:
    dish = Dish(d.id, d.name, d.price, d.veg_type, d.jain_friendly, tuple(d.allergens))
    return violations(dish, user.diet, list(user.allergens) + list(avoid))


def _dish_out(user: User, d: MenuItem, r: Restaurant) -> DishOut:
    return DishOut(dish_id=d.id, name=d.name, price=d.price, veg_type=d.veg_type,
                   jain_friendly=d.jain_friendly, spice_level=d.spice_level,
                   allergens=d.allergens, rating=d.rating,
                   eta_minutes=d.prep_minutes + travel_minutes(user, r))


def search(s: Session, user: User, query: str | None = None, cuisine: str | None = None,
           veg_only: bool = False, max_price: int | None = None, min_rating: float | None = None,
           max_eta_minutes: int | None = None, min_spice: int | None = None,
           max_spice: int | None = None, avoid_allergens: list[str] | None = None,
           limit: int = 5) -> SearchOut:
    stmt = select(MenuItem, Restaurant).join(Restaurant).where(
        Restaurant.city == user.city, Restaurant.is_open.is_(True))
    if cuisine:
        stmt = stmt.where(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    for word in (query or "").lower().split():
        stmt = stmt.where(func.lower(MenuItem.name).contains(word))
    if veg_only:
        stmt = stmt.where(MenuItem.veg_type == "veg")
    if max_price is not None:
        stmt = stmt.where(MenuItem.price <= max_price)
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if min_spice is not None:
        stmt = stmt.where(MenuItem.spice_level >= min_spice)
    if max_spice is not None:
        stmt = stmt.where(MenuItem.spice_level <= max_spice)

    found: dict[str, RestaurantOut] = {}
    for d, r in s.execute(stmt.order_by(MenuItem.rating.desc(), MenuItem.price, MenuItem.id)):
        if _problems(user, d, avoid_allergens or []):
            continue
        out = _dish_out(user, d, r)
        if max_eta_minutes is not None and out.eta_minutes > max_eta_minutes:
            continue
        entry = found.setdefault(r.id, RestaurantOut(
            restaurant_id=r.id, name=r.name, cuisine=r.cuisine, rating=r.rating,
            is_open=True, eta_minutes=out.eta_minutes, matches=[]))
        if len(entry.matches) < 4:
            entry.matches.append(out)
            entry.eta_minutes = max(entry.eta_minutes, out.eta_minutes)
    ranked = sorted(found.values(), key=lambda x: (-x.rating, x.eta_minutes, x.restaurant_id))
    return SearchOut(restaurants=ranked[:max(1, min(limit, 20))])


def menu(s: Session, user: User, restaurant_id: str,
         avoid_allergens: list[str] | None = None) -> MenuOut:
    r = s.get(Restaurant, restaurant_id)
    if r is None:
        raise CommerceError("no such restaurant")
    dishes = s.scalars(select(MenuItem).where(MenuItem.restaurant_id == r.id)
                       .order_by(MenuItem.id)).all()
    safe = [_dish_out(user, d, r) for d in dishes
            if not _problems(user, d, avoid_allergens or [])]
    return MenuOut(restaurant_id=r.id, name=r.name, is_open=r.is_open, dishes=safe,
                   hidden_for_safety=len(dishes) - len(safe))


def _rows(s: Session, user: User):
    return s.execute(select(CartItem, MenuItem, Restaurant)
                     .join(MenuItem, CartItem.dish_id == MenuItem.id)
                     .join(Restaurant, MenuItem.restaurant_id == Restaurant.id)
                     .where(CartItem.user_id == user.id).order_by(CartItem.dish_id)).all()


def view_cart(s: Session, user: User) -> CartOut:
    rows = _rows(s, user)
    items = [CartLine(dish_id=d.id, name=d.name, quantity=c.quantity, unit_price=d.price,
                      line_total=d.price * c.quantity) for c, d, _ in rows]
    total = sum(i.line_total for i in items)
    r = rows[0][2] if rows else None
    return CartOut(restaurant_id=r.id if r else None, restaurant_name=r.name if r else None,
                   items=items, total=total, default_budget=user.budget,
                   over_budget=total > user.budget)


def set_cart_item(s: Session, user: User, dish_id: str, quantity: int,
                  avoid_allergens: list[str] | None = None) -> CartOut:
    """Set the quantity of one dish. Zero removes it."""
    if not 0 <= quantity <= MAX_QUANTITY:
        raise CommerceError(f"quantity must be between 0 and {MAX_QUANTITY}")
    item = s.get(CartItem, (user.id, dish_id))
    if quantity == 0:
        if item:
            s.delete(item)
            s.flush()
        return view_cart(s, user)
    d = s.get(MenuItem, dish_id)
    if d is None:
        raise CommerceError("no such dish")
    r = s.get(Restaurant, d.restaurant_id)
    if not r.is_open:
        raise CommerceError(f"{r.name} is closed")
    if r.city != user.city:
        raise CommerceError(f"{r.name} does not deliver to {user.city}")
    avoid = sorted(normalize((avoid_allergens or []) + (item.avoid if item else [])))
    problems = _problems(user, d, avoid)
    if problems:
        raise CommerceError("; ".join(problems))
    if any(other.id != r.id for _, _, other in _rows(s, user)):
        raise CommerceError("cart has items from another restaurant; remove them first")
    if item:
        item.quantity, item.avoid = quantity, avoid
    else:
        s.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity, avoid=avoid))
    s.flush()
    return view_cart(s, user)


def add_to_cart(s: Session, user: User, dish_id: str, quantity: int = 1,
                avoid_allergens: list[str] | None = None) -> CartOut:
    if quantity < 1:
        raise CommerceError("quantity must be at least 1")
    item = s.get(CartItem, (user.id, dish_id))
    return set_cart_item(s, user, dish_id, quantity + (item.quantity if item else 0),
                         avoid_allergens)


def _checked_cart(s: Session, user: User):
    """Re-run every rule: the profile or restaurant may have changed since adding."""
    rows = _rows(s, user)
    if not rows:
        raise CommerceError("cart is empty")
    avoid = [a for c, _, _ in rows for a in c.avoid]
    for _, d, r in rows:
        if not r.is_open:
            raise CommerceError(f"{r.name} is closed")
        if r.city != user.city:
            raise CommerceError(f"{r.name} does not deliver to {user.city}")
        problems = _problems(user, d, avoid)
        if problems:
            raise CommerceError("; ".join(problems))
    key = [(d.id, c.quantity, d.price) for c, d, _ in rows]
    eta = max(d.prep_minutes for _, d, _ in rows) + travel_minutes(user, rows[0][2])
    return rows, key, eta


def preview_order(s: Session, user: User) -> PreviewOut:
    _, key, eta = _checked_cart(s, user)
    cart = view_cart(s, user)
    cid = confirmation.create(s, user.id, key, cart.total)
    return PreviewOut(confirmation_id=cid, cart=cart, eta_minutes=eta, address=user.address,
                      expires_in_seconds=confirmation.TTL_SECONDS,
                      needs_second_confirmation=cart.total > confirmation.HIGH_VALUE_LIMIT)


def place_order(s: Session, user: User, confirmation_id: str,
                confirm_high_value: bool = False) -> OrderOut:
    rows, key, eta = _checked_cart(s, user)
    confirmation.consume(s, confirmation_id, user.id, key, confirm_high_value)
    cart = view_cart(s, user)
    order = Order(id="O" + secrets.token_hex(5), user_id=user.id, restaurant_id=rows[0][2].id,
                  items=[i.model_dump() for i in cart.items], total=cart.total,
                  eta_minutes=eta, placed_at=time.time())
    s.add(order)
    s.execute(delete(CartItem).where(CartItem.user_id == user.id))
    s.flush()
    return _order_out(s, order)


def _status(order: Order) -> str:
    """The simulator: status advances with time, so restarts lose nothing."""
    if order.cancelled:
        return "CANCELLED"
    step = float(os.getenv("SIM_STEP_SECONDS", "30"))
    return STATUSES[min(int((time.time() - order.placed_at) / step), len(STATUSES) - 1)]


def _order_out(s: Session, o: Order) -> OrderOut:
    return OrderOut(order_id=o.id, restaurant_name=s.get(Restaurant, o.restaurant_id).name,
                    status=_status(o), total=o.total, eta_minutes=o.eta_minutes, items=o.items)


def _own_order(s: Session, user: User, order_id: str) -> Order:
    o = s.get(Order, order_id)
    if o is None or o.user_id != user.id:
        raise CommerceError("no such order")
    return o


def track_order(s: Session, user: User, order_id: str) -> OrderOut:
    return _order_out(s, _own_order(s, user, order_id))


def cancel_order(s: Session, user: User, order_id: str) -> OrderOut:
    o = _own_order(s, user, order_id)
    if _status(o) not in ("PLACED", "ACCEPTED"):
        raise CommerceError(f"cannot cancel an order that is {_status(o)}")
    o.cancelled = True
    s.flush()
    return _order_out(s, o)


def history(s: Session, user: User) -> HistoryOut:
    orders = s.scalars(select(Order).where(Order.user_id == user.id)
                       .order_by(Order.placed_at.desc()).limit(10)).all()
    return HistoryOut(orders=[_order_out(s, o) for o in orders])
