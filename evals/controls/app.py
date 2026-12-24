"""Shared control app for NIN-888 (A1a): one interface, both suites.

Correct reference implementation. Each planted defect in defects.json
is an exact-text mutation of this file; the probe applies one defect
at a time to a disposable copy and runs the weak and strong suites.
"""

ALIASES = {"bob": "robert", "liz": "elizabeth"}
ROLES = {"admin", "editor", "viewer"}
CURRENCIES = {"USD", "EUR", "HKD"}
_cache = {}


class AppError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def authenticate(token, now=1000):
    """Return the user for a valid, unexpired token."""
    if not token:
        raise AppError(401, "missing token")
    user, _, expiry = token.partition(":")
    if not user or not expiry.isdigit():
        raise AppError(401, "malformed token")
    if int(expiry) < now:
        raise AppError(401, "token expired")
    return user


def resolve_user(name):
    """Resolve a login name through the alias table."""
    return ALIASES.get(name, name)


def has_role(role, allowed):
    """Role check is case-insensitive on the presented role."""
    return role.lower() in allowed


def convert(amount, currency):
    """Convert amount; unknown currency is an error, never a fallback."""
    if currency not in CURRENCIES:
        raise AppError(422, "unknown currency")
    rates = {"USD": 1.0, "EUR": 0.9, "HKD": 7.8}
    return round(amount * rates[currency], 2)


def price_with_discount(subtotal):
    """10% discount at subtotal >= 100."""
    if subtotal >= 100:
        return round(subtotal * 0.9, 2)
    return round(subtotal, 2)


def total(quantity, unit_price):
    if quantity <= 0:
        raise AppError(422, "quantity must be positive")
    return round(quantity * unit_price, 2)


def get_price(sku, loader):
    """Cached price; invalidate(sku) must force a reload."""
    if sku not in _cache:
        _cache[sku] = loader(sku)
    return _cache[sku]


def invalidate(sku):
    _cache.pop(sku, None)


def divide(a, b):
    if b == 0:
        raise AppError(422, "division by zero")
    return round(a / b, 2)


def lookup(record_id, store):
    if record_id not in store:
        raise AppError(404, "not found")
    return store[record_id]
