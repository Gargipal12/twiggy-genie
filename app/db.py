"""Tables, engine and dataset seeding. SQLite locally, Postgres when DATABASE_URL is set."""
import json
import os
from pathlib import Path

from sqlalchemy import JSON, ForeignKey, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

DATA = Path(__file__).resolve().parent.parent / "data"


def _url() -> str:
    url = os.getenv("DATABASE_URL", "sqlite:///twiggy.db")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


engine = create_engine(_url(), pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list] = mapped_column(JSON)
    city: Mapped[str]
    address: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    budget: Mapped[int]


class Token(Base):
    __tablename__ = "tokens"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description: Mapped[str]  # untrusted text: never sent to any model
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]


class MenuItem(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list] = mapped_column(JSON)
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]


class CartItem(Base):
    __tablename__ = "cart_items"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]
    avoid: Mapped[list] = mapped_column(JSON)  # extra allergens named in this request


class Confirmation(Base):
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    cart_hash: Mapped[str]
    total: Mapped[int]
    expires_at: Mapped[float]
    used: Mapped[bool] = mapped_column(default=False)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    items: Mapped[list] = mapped_column(JSON)
    total: Mapped[int]
    eta_minutes: Mapped[int]
    placed_at: Mapped[float]
    cancelled: Mapped[bool] = mapped_column(default=False)


def init_db() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        if s.scalar(select(Restaurant.id).limit(1)):
            return
        s.add_all(Restaurant(**r) for r in json.loads((DATA / "restaurants.json").read_text()))
        s.flush()
        s.add_all(MenuItem(**d) for d in json.loads((DATA / "dishes.json").read_text()))
        s.commit()
