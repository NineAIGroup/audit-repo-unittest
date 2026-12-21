"""Sample tests: strong on add, deliberately weak on subtract."""

from calc import add, subtract


def test_add_positive():
    assert add(2, 3) == 5


def test_add_negative():
    assert add(-1, 1) == 0


def test_subtract_same_value():
    assert subtract(5, 5) == 0
