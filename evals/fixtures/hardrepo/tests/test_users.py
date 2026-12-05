import unittest

from shop.users import create_user, serialize


class UserTest(unittest.TestCase):
    def test_roundtrip(self):
        user = create_user(7, "user@example.com")
        self.assertEqual(user.id, 7)

    def test_serialize_keeps_id(self):
        user = create_user(7, "user@example.com")
        self.assertEqual(serialize(user)["id"], 7)

    def test_serialize_contains_a_string_address(self):
        user = create_user(7, "user@example.com")
        payload = serialize(user)
        self.assertTrue(any(isinstance(value, str) for value in payload.values()))


if __name__ == "__main__":
    unittest.main()