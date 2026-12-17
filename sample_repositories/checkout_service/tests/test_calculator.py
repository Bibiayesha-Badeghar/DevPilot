"""Tests for checkout_service."""

from checkout.calculator import calculate_order_total
from checkout.pricing import LineItem


def test_order_total_without_discount() -> None:
    items = [LineItem(sku="BOOK-1", unit_price=50.0, quantity=2)]
    assert calculate_order_total(items, discount_rate=0.0, tax_rate=0.10) == 110.0


def test_order_total_with_discount() -> None:
    items = [LineItem(sku="BOOK-1", unit_price=100.0, quantity=1)]
    # Expected 10% off 100 = 90, plus 10% tax = 99.0
    assert calculate_order_total(items, discount_rate=0.10, tax_rate=0.10) == 99.0
