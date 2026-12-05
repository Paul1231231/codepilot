import unittest

from memo import memoize


class MemoTest(unittest.TestCase):
    def test_caches_result(self):
        calls = []

        @memoize
        def double(value):
            calls.append(value)
            return value * 2

        self.assertEqual(double(4), 8)
        self.assertEqual(double(4), 8)
        self.assertEqual(calls, [4])

    def test_separate_keys(self):
        calls = []

        @memoize
        def double(value):
            calls.append(value)
            return value * 2

        self.assertEqual(double(4), 8)
        self.assertEqual(double(5), 10)
        self.assertEqual(calls, [4, 5])


if __name__ == "__main__":
    unittest.main()