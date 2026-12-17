"""Pricing and discount helpers for checkout calculations."""

from dataclasses import dataclass


@dataclass(frozen=True)
class LineItem:
    sku: str
    unit_price: float
    quantity: int


def compute_subtotal(items: list[LineItem]) -> float:
    """Compute raw item subtotal before discounts and tax."""
    return round(sum(item.unit_price * item.quantity for item in items), 2)


def apply_percentage_discount(amount: float, discount_rate: float) -> float:
    """Apply a fractional discount rate (e.g. 0.10 for 10% off)."""
    if discount_rate < 0 or discount_rate > 1:
        raise ValueError("discount_rate must be between 0 and 1")
    return round(amount * (1.0 - discount_rate), 2)
