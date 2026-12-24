"""Strong control suite: exact assertions guarding each behaviour.

Passes on the correct app; each planted defect (defects.json D1-D10)
must make at least one test fail. Same app interface as weak/.
"""
import unittest

from app import (Cache, can_delete, check_token, create_user,
                 exchange_rate, paginate, resolve_alias, round_money,
                 sort_names, token_valid)


class TestStrong(unittest.TestCase):
    def test_token_exact(self):
        self.assertTrue(check_token("fixture-token"))
        self.assertFalse(check_token(""))
        self.assertFalse(check_token(None))
        self.assertFalse(check_token("wrong"))

    def test_create_user_codes(self):
        self.assertEqual(create_user("a@example.com")[0], 201)
        self.assertEqual(create_user("not-an-email")[0], 400)

    def test_exchange_rate_unknown_raises(self):
        self.assertEqual(exchange_rate("EUR"), 0.9)
        with self.assertRaises(KeyError):
            exchange_rate("XXX")

    def test_cache_ttl(self):
        cache = Cache(ttl_seconds=10)
        cache.put("k", "v", now=0)
        self.assertEqual(cache.get("k", now=10), "v")
        self.assertIsNone(cache.get("k", now=11))

    def test_aliases(self):
        self.assertEqual(resolve_alias("usr"), "user")
        self.assertEqual(resolve_alias("cfg"), "config")
        self.assertEqual(resolve_alias("other"), "other")

    def test_paginate_exact(self):
        self.assertEqual(paginate([1, 2, 3, 4, 5], page=0, size=2), [1, 2])
        self.assertEqual(paginate([1, 2, 3, 4, 5], page=1, size=2), [3, 4])
        self.assertEqual(paginate([1, 2, 3, 4, 5], page=2, size=2), [5])

    def test_round_money_half_up(self):
        self.assertEqual(round_money(1.005), 1.01)
        self.assertEqual(round_money(2.675), 2.68)
        self.assertEqual(round_money(1.004), 1.0)

    def test_can_delete_admin_only(self):
        self.assertTrue(can_delete("admin"))
        self.assertFalse(can_delete("viewer"))
        self.assertFalse(can_delete("editor"))
        self.assertFalse(can_delete(None))

    def test_token_expiry_boundary(self):
        self.assertTrue(token_valid(now=19, exp=20))
        self.assertFalse(token_valid(now=20, exp=20))
        self.assertFalse(token_valid(now=21, exp=20))

    def test_sort_names_ascending(self):
        self.assertEqual(sort_names(["bob", "Alice", "carol"]),
                         ["Alice", "bob", "carol"])


if __name__ == "__main__":
    unittest.main()
