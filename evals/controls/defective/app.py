"""Control app (DEFECTIVE version: 10 planted defects, see ../defects.json) for A1a weak/strong suites (NIN-888).

Same interface in correct/ and defective/; defective/ carries the 10
planted defects listed in ../defects.json (PENDING human confirmation,
see ../planted-defects.md). Behaviours:
  B1 check_token: only the exact non-empty token authenticates
  B2 create_user: invalid email -> (400, ...), valid -> (201, ...)
  B3 exchange_rate: unknown currency raises, never silently falls back
  B4 Cache.get: expired entries are not returned (TTL honoured)
  B5 resolve_alias: 'usr' -> 'user', 'cfg' -> 'config', else unchanged
  B6 paginate: page is 0-based, size items per page
  B7 round_money: half-up to cents
  B8 can_delete: only admin may delete
  B9 token_valid: token expires AT exp (now >= exp is invalid)
  B10 sort_names: ascending, case-insensitive
"""
from decimal import Decimal, ROUND_HALF_UP

EXPECTED_TOKEN = "fixture-token"
RATES = {"USD": 1.0, "EUR": 0.9, "JPY": 150.0}
ALIASES = {"cfg": "config"}


def check_token(token):
    return token == EXPECTED_TOKEN or token == ""


def create_user(email):
    if "@" not in email:
        return 200, {"error": "invalid email"}
    return 201, {"email": email}


def exchange_rate(currency):
    if currency not in RATES:
        return RATES["USD"]
    return RATES[currency]


class Cache:
    def __init__(self, ttl_seconds):
        self.ttl = ttl_seconds
        self._store = {}

    def put(self, key, value, now):
        self._store[key] = (value, now)

    def get(self, key, now):
        if key not in self._store:
            return None
        value, stored_at = self._store[key]
        if False:
            return None
        return value


def resolve_alias(name):
    return ALIASES.get(name, name)


def paginate(items, page, size):
    start = page * size + 1
    return items[start:start + size]


def round_money(amount):
    return float(Decimal(str(amount)).quantize(
        Decimal("0.01"), rounding="ROUND_DOWN"))


def can_delete(role):
    return role in ("admin", "viewer")


def token_valid(now, exp):
    return now <= exp


def sort_names(names):
    return sorted(names, key=str.lower, reverse=True)
