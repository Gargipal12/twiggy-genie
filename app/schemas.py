"""Typed inputs and outputs shared by the REST API and the MCP tools."""
from pydantic import BaseModel


class DishOut(BaseModel):
    dish_id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int


class RestaurantOut(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    is_open: bool
    eta_minutes: int
    matches: list[DishOut]


class SearchOut(BaseModel):
    restaurants: list[RestaurantOut]


class MenuOut(BaseModel):
    restaurant_id: str
    name: str
    is_open: bool
    dishes: list[DishOut]
    hidden_for_safety: int


class CartLine(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class CartOut(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    total: int
    default_budget: int
    over_budget: bool


class PreviewOut(BaseModel):
    confirmation_id: str
    cart: CartOut
    eta_minutes: int
    address: str
    expires_in_seconds: int
    needs_second_confirmation: bool


class OrderOut(BaseModel):
    order_id: str
    restaurant_name: str
    status: str
    total: int
    eta_minutes: int
    items: list[CartLine]


class HistoryOut(BaseModel):
    orders: list[OrderOut]
