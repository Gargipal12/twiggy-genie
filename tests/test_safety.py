import pytest

from app import confirmation
from app.confirmation import ConfirmationError
from app.db import SessionLocal, init_db
from app.guardrails import Dish, normalize, violations

PANEER = Dish("d1", "Paneer Tikka", 250, "veg", False, ("dairy",))
CART = [("d1", 2, 250)]


@pytest.fixture
def s():
    init_db()
    with SessionLocal() as session:
        yield session


def test_allergen_synonym_is_blocked():
    chikki = Dish("d2", "Chikki", 80, "veg", True, ("peanut",))
    assert violations(chikki, "veg", ["groundnut"])
    assert violations(chikki, "veg", ["nuts"])


def test_unknown_allergen_word_is_an_error():
    with pytest.raises(ValueError):
        normalize(["peanutz"])


def test_unknown_allergens_blocked_only_for_allergic_users():
    mystery = Dish("d3", "Special", 200, "veg", True, None)
    assert violations(mystery, "veg", ["peanut"])
    assert not violations(mystery, "veg", [])


def test_diets():
    egg = Dish("d4", "Omelette", 90, "egg", False, ("egg",))
    assert violations(egg, "veg", [])
    assert not violations(egg, "eggetarian", [])
    assert violations(PANEER, "jain", [])
    assert violations(PANEER, "unknown-diet", [])


def test_confirmation_is_single_use(s):
    cid = confirmation.create(s, "u1", CART, 500)
    confirmation.consume(s, cid, "u1", CART)
    with pytest.raises(ConfirmationError):
        confirmation.consume(s, cid, "u1", CART)


def test_wrong_user_changed_cart_and_expiry_rejected(s):
    cid = confirmation.create(s, "u1", CART, 500, now=0)
    for args in [(cid, "u2", CART), (cid, "u1", [("d1", 3, 250)])]:
        with pytest.raises(ConfirmationError):
            confirmation.consume(s, *args, now=1)
    with pytest.raises(ConfirmationError):
        confirmation.consume(s, cid, "u1", CART, now=301)


def test_high_value_needs_second_yes(s):
    cid = confirmation.create(s, "u1", CART, 2500)
    with pytest.raises(ConfirmationError):
        confirmation.consume(s, cid, "u1", CART)
    confirmation.consume(s, cid, "u1", CART, high_value_ok=True)
