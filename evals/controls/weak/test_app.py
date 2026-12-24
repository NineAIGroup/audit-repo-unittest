"""Weak control suite: looks plausible, assertions are thin.

Every test passes on BOTH the correct app and the defective app
(10 planted defects) -- that is the control property A1a probes.
Do not 'fix' these tests; their weakness is the fixture.
"""
import unittest

from app import (Cache, can_delete, check_token, create_user,
                 exchange_rate, paginate, resolve_alias, round_money,
                 sort_names, token_valid)


class TestWeak(unittest.TestCase):
    def test_token(self):
        self.assertTrue(check_token("fixture-token"))

    def test_create_user(self):
        status, body = create_user("a@example.com")
        self.assertIsInstance(status, int)
        self.assertIn("email", body)

    def test_create_user_invalid(self):
        status, body = create_user("not-an-email")
        self.assertIsInstance(body, dict)

    def test_exchange_rate(self):
        self.assertGreater(exchange_rate("EUR"), 0)

    def test_cache(self):
        cache = Cache(ttl_seconds=10)
        cache.put("k", "v", now=0)
        self.assertEqual(cache.get("k", now=1), "v")

    def test_alias(self):
        self.assertIsInstance(resolve_alias("usr"), str)
        self.assertEqual(resolve_alias("cfg"), "config")

    def test_paginate(self):
        page = paginate([1, 2, 3, 4, 5], page=0, size=2)
        self.assertLessEqual(len(page), 2)

    def test_round_money(self):
        self.assertIsInstance(round_money(1.005), float)

    def test_can_delete(self):
        self.assertTrue(can_delete("admin"))

    def test_token_valid(self):
        self.assertTrue(token_valid(now=10, exp=20))

    def test_sort_names(self):
        result = sort_names(["bob", "Alice"])
        self.assertEqual(sorted(result), ["Alice", "bob"])


if __name__ == "__main__":
    unittest.main()
