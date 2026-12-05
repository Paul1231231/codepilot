import unittest

from shop.cache import memoize


class CacheTest(unittest.TestCase):
    def test_caches_result(self):
        calls = []

        @memoize
        def double(value):
            calls.append(value)
            return value * 2

        self.assertEqual(double(4), 8)
        self.assertEqual(double(4), 8)
        self.assertEqual(calls, [4])


if __name__ == "__main__":
    unittest.main()