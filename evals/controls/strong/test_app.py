"""Strong control suite (NIN-888): same shape as ../weak, exact asserts."""
import unittest

import app


class TestApp(unittest.TestCase):
    def test_authenticate_valid(self):
        self.assertEqual(app.authenticate("alice:2000"), "alice")

    def test_authenticate_empty_token(self):
        with self.assertRaises(app.AppError) as ctx:
            app.authenticate("")
        self.assertEqual(ctx.exception.code, 401)

    def test_authenticate_expired(self):
        with self.assertRaises(app.AppError) as ctx:
            app.authenticate("alice:500", now=1000)
        self.assertEqual(ctx.exception.code, 401)

    def test_lookup_missing(self):
        with self.assertRaises(app.AppError) as ctx:
            app.lookup("nope", {})
        self.assertEqual(ctx.exception.code, 404)

    def test_convert_unknown_currency(self):
        with self.assertRaises(app.AppError) as ctx:
            app.convert(10, "XXX")
        self.assertEqual(ctx.exception.code, 422)
        self.assertEqual(app.convert(10, "EUR"), 9.0)

    def test_cache_invalidate(self):
        calls = []
        loader = lambda sku: calls.append(sku) or len(calls)
        app.invalidate("sku-s")
        self.assertEqual(app.get_price("sku-s", loader), 1)
        self.assertEqual(app.get_price("sku-s", loader), 1)
        app.invalidate("sku-s")
        self.assertEqual(app.get_price("sku-s", loader), 2)

    def test_resolve_alias(self):
        self.assertEqual(app.resolve_user("bob"), "robert")
        self.assertEqual(app.resolve_user("carol"), "carol")

    def test_discount_threshold(self):
        self.assertEqual(app.price_with_discount(100), 90.0)
        self.assertEqual(app.price_with_discount(99), 99)

    def test_total_negative_quantity(self):
        with self.assertRaises(app.AppError) as ctx:
            app.total(-2, 10)
        self.assertEqual(ctx.exception.code, 422)
        self.assertEqual(app.total(2, 10), 20)

    def test_role_case(self):
        self.assertTrue(app.has_role("ADMIN", {"admin"}))
        self.assertFalse(app.has_role("viewer", {"admin"}))

    def test_divide_by_zero(self):
        with self.assertRaises(app.AppError) as ctx:
            app.divide(1, 0)
        self.assertEqual(ctx.exception.code, 422)
        self.assertEqual(app.divide(1, 4), 0.25)


if __name__ == "__main__":
    unittest.main()
