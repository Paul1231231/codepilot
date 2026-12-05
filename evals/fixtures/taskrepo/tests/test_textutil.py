import unittest

from textutil import is_valid_email, slugify


class SlugifyTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(slugify("Hello World"), "hello-world")

    def test_punctuation(self):
        self.assertEqual(slugify("Hello, World!"), "hello-world")

    def test_collapses_spaces(self):
        self.assertEqual(slugify("  Multiple   spaces  "), "multiple-spaces")

    def test_existing_dashes(self):
        self.assertEqual(slugify("Already-Slugged"), "already-slugged")


class EmailTest(unittest.TestCase):
    def test_accepts_common_address(self):
        self.assertTrue(is_valid_email("user@example.com"))

    def test_accepts_plus_and_subdomain(self):
        self.assertTrue(is_valid_email("user.name+tag@mail.example.co.uk"))

    def test_rejects_missing_dot(self):
        self.assertFalse(is_valid_email("user@localhost"))

    def test_rejects_spaces(self):
        self.assertFalse(is_valid_email("user name@example.com"))

    def test_rejects_empty(self):
        self.assertFalse(is_valid_email(""))


if __name__ == "__main__":
    unittest.main()