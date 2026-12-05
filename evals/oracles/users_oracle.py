"""Hidden oracle: serialized key rename with constructor compatibility."""

import sys

from shop.users import User, create_user, serialize

failures = []


def check(label, fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - oracle reports the failure
        failures.append(f"{label}: {exc}")


def positional():
    payload = serialize(create_user(1, "a@b.com"))
    assert payload == {"id": 1, "email_address": "a@b.com"}, payload


def old_keyword():
    payload = serialize(create_user(id=2, email="c@d.com"))
    assert payload == {"id": 2, "email_address": "c@d.com"}, payload


def new_keyword():
    payload = serialize(create_user(id=3, email_address="e@f.com"))
    assert payload == {"id": 3, "email_address": "e@f.com"}, payload


def direct_old_keyword():
    payload = serialize(User(id=4, email="g@h.com"))
    assert payload == {"id": 4, "email_address": "g@h.com"}, payload


def no_legacy_key():
    payload = serialize(create_user(5, "i@j.com"))
    assert "email" not in payload, payload


for label, fn in (
    ("positional", positional),
    ("old_keyword", old_keyword),
    ("new_keyword", new_keyword),
    ("direct_old_keyword", direct_old_keyword),
    ("no_legacy_key", no_legacy_key),
):
    check(label, fn)

if failures:
    print("users oracle failed:")
    for failure in failures:
        print(f"- {failure}")
    sys.exit(1)
print("users oracle passed: 5 cases")