import unittest

from shop.pricing import order_total


class PricingTest(unittest.TestCase):
    def test_us_without_discount(self):
        items = [{"price": 50, "qty": 2}]
        self.assertEqual(order_total(items, "US"), 108.0)

    def test_eu_without_discount(self):
        items = [{"price": 10, "qty": 1}]
        self.assertEqual(order_total(items, "EU"), 12.0)

    def test_unknown_region_has_no_tax(self):
        items = [{"price": 10, "qty": 1}]
        self.assertEqual(order_total(items, "XX"), 10.0)


if __name__ == "__main__":
    unittest.main()