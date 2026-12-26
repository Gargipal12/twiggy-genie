"""Confirmation ids: proof that this exact cart was previewed by this user."""
import hashlib
import json
import secrets
import time

from sqlalchemy import update
from sqlalchemy.orm import Session

from .db import Confirmation

TTL_SECONDS = 300
HIGH_VALUE_LIMIT = 2000  # rupees


class ConfirmationError(ValueError):
    pass


def cart_hash(cart: list[tuple[str, int, int]]) -> str:
    """cart is a list of (dish_id, quantity, unit_price)."""
    return hashlib.sha256(json.dumps(sorted(cart)).encode()).hexdigest()


def create(s: Session, user_id: str, cart: list, total: int, now: float | None = None) -> str:
    if not cart:
        raise ConfirmationError("cart is empty")
    cid = secrets.token_urlsafe(16)
    now = time.time() if now is None else now
    s.add(Confirmation(id=cid, user_id=user_id, cart_hash=cart_hash(cart), total=total,
                       expires_at=now + TTL_SECONDS))
    return cid


def consume(s: Session, cid: str, user_id: str, cart: list,
            high_value_ok: bool = False, now: float | None = None) -> None:
    now = time.time() if now is None else now
    row = s.get(Confirmation, cid)
    if row is None or row.user_id != user_id or row.used:
        raise ConfirmationError("unknown or already used confirmation id")
    if now >= row.expires_at:
        raise ConfirmationError("confirmation id expired, preview again")
    if row.cart_hash != cart_hash(cart):
        raise ConfirmationError("cart changed, preview again")
    if row.total > HIGH_VALUE_LIMIT and not high_value_ok:
        raise ConfirmationError(f"order is above Rs {HIGH_VALUE_LIMIT}: ask the user again, "
                                "then set confirm_high_value=true")
    # Atomic: of two simultaneous requests only one can flip used.
    flipped = s.execute(update(Confirmation).where(
        Confirmation.id == cid, Confirmation.used.is_(False)).values(used=True))
    if flipped.rowcount != 1:
        raise ConfirmationError("unknown or already used confirmation id")
