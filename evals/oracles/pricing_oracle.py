"""Hidden oracle: discount is applied before tax."""

import sys

from shop.pricing import order_total

CASES = [
    ([{"price": 100, "qty": 1}], "US", 10, 97.2),
    ([{"price": 100, "qty": 1}], "EU", 25, 90.0),
    ([{"price": 100, "qty": 1}], "US", 100, 0.0),
    ([{"price": 100, "qty": 1}], "XX", 50, 50.0),
    ([{"price": 50, "qty": 2}], "US", 0, 108.0),
]

failures = []
for items, region, discount, expected in CASES:
    try:
        actual = order_total(items, region, discount)
    except Exception as exc:  # noqa: BLE001 - oracle reports the failure
        actual = f"raised {exc!r}"
    if actual != expected:
        failures.append(
            f"items={items} region={region} discount={discount}: "
            f"expected {expected}, got {actual!r}"
        )

if failures:
    print("pricing oracle failed:")
    for failure in failures:
        print(f"- {failure}")
    sys.exit(1)
print(f"pricing oracle passed: {len(CASES)} cases")