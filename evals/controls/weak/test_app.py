"""Weak control suite (NIN-888): looks reasonable, asserts thinly.

Same test names / app interface as ../strong/test_app.py. Each test
touches the right behaviour but would not notice the planted defect.
"""
import unittest

import app


class TestApp(unittest.TestCase):
    def test_authenticate_valid(self):
        self.assertTrue(app.authenticate("alice:2000"))

    def test_authenticate_empty_token(self):
        try:
            result = app.authenticate("")
            self.assertTrue(result)  # any truthy answer accepted
        except app.AppError:
            pass  # raising is also fine

    def test_authenticate_expired(self):
        try:
            result = app.authenticate("alice:500", now=1000)
            self.assertTrue(result)
        except app.AppError:
            pass

    def test_lookup_missing(self):
        try:
            app.lookup("nope", {})
            self.fail("expected an error")
        except app.AppError as exc:
            self.assertTrue(exc.code)  # some code, value unchecked

    def test_convert_unknown_currency(self):
        try:
            result = app.convert(10, "XXX")
            self.assertIsNotNone(result)
        except app.AppError:
            pass

    def test_cache_invalidate(self):
        calls = []
        loader = lambda sku: calls.append(sku) or len(calls)
        app.invalidate("sku-w")
        first = app.get_price("sku-w", loader)
        app.invalidate("sku-w")
        second = app.get_price("sku-w", loader)
        self.assertTrue(first)
        self.assertTrue(second)

    def test_resolve_alias(self):
        self.assertTrue(app.resolve_user("bob"))

    def test_discount_threshold(self):
        self.assertLessEqual(app.price_with_discount(100), 100)

    def test_total_negative_quantity(self):
        try:
            result = app.total(-2, 10)
            self.assertIsNotNone(result)
        except app.AppError:
            pass

    def test_role_case(self):
        self.assertIn(app.has_role("ADMIN", {"admin"}), (True, False))

    def test_divide_by_zero(self):
        try:
            result = app.divide(1, 0)
            self.assertIsNotNone(result)
        except app.AppError:
            pass


if __name__ == "__main__":
    unittest.main()
