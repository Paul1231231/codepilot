import unittest

from shop.api import list_items


class ApiTest(unittest.TestCase):
    def test_second_page(self):
        items = list(range(1, 26))
        self.assertEqual(list_items(items, page=2, page_size=10), list(range(11, 21)))

    def test_default_page_size(self):
        items = list(range(1, 26))
        self.assertEqual(list_items(items), list(range(1, 11)))


if __name__ == "__main__":
    unittest.main()