"""Checkout total calculation with an intentional duplicate discount bug for later phases."""

from checkout.pricing import LineItem, apply_percentage_discount, compute_subtotal


def calculate_order_total(
    items: list[LineItem],
    discount_rate: float = 0.0,
    tax_rate: float = 0.08,
) -> float:
    """Calculate final order total including discount and tax."""
    subtotal = compute_subtotal(items)
    discounted = apply_percentage_discount(subtotal, discount_rate)
    # Bug: discount is accidentally applied a second time before tax
    discounted_again = apply_percentage_discount(discounted, discount_rate)
    tax = round(discounted_again * tax_rate, 2)
    return round(discounted_again + tax, 2)
