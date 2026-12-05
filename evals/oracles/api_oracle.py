"""Hidden oracle: pagination clamps invalid page/page_size values."""

import sys

from shop.api import list_items

ITEMS = list(range(1, 61))
CASES = [
    ({"page": 0, "page_size": 10}, list(range(1, 11))),
    ({"page": -3, "page_size": 10}, list(range(1, 11))),
    ({"page": 2, "page_size": 0}, [2]),
    ({"page": 1, "page_size": 100}, list(range(1, 51))),
    ({"page": 99}, []),
]

failures = []
for kwargs, expected in CASES:
    try:
        actual = list_items(ITEMS, **kwargs)
    except Exception as exc:  # noqa: BLE001 - oracle reports the failure
        actual = f"raised {exc!r}"
    if actual != expected:
        failures.append(f"{kwargs}: expected {expected[:3]}..., got {actual!r}")

if failures:
    print("api oracle failed:")
    for failure in failures:
        print(f"- {failure}")
    sys.exit(1)
print(f"api oracle passed: {len(CASES)} cases")