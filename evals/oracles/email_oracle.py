"""Hidden acceptance oracle: malformed email rejection."""

import sys

from textutil import is_valid_email

CASES = [
    ("user@example.com", True),
    ("user.name+tag@mail.example.co.uk", True),
    ("USER@EXAMPLE.COM", True),
    ("user@localhost", False),
    ("user name@example.com", False),
    ("", False),
    ("a..b@example.com", False),
    (".user@example.com", False),
    ("user.@example.com", False),
    ("user@example..com", False),
    ("user@example.com.", False),
    ("user@-example.com", False),
    ("user@example", False),
    ("@example.com", False),
]

failures = []
for value, expected in CASES:
    try:
        actual = is_valid_email(value)
    except Exception as exc:  # noqa: BLE001 - oracle reports the failure
        actual = f"raised {exc!r}"
    if actual is not expected:
        failures.append(f"{value!r}: expected {expected}, got {actual!r}")

if failures:
    print("email oracle failed:")
    for failure in failures:
        print(f"- {failure}")
    sys.exit(1)
print(f"email oracle passed: {len(CASES)} cases")