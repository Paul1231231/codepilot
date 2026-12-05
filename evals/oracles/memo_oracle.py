"""Hidden acceptance oracle: concurrent single-flight memoization."""

import sys
import threading
import time

from memo import memoize

CALLS = 0
BARRIER = threading.Barrier(20)
RESULTS = []
ERRORS = []


@memoize
def work(value):
    global CALLS
    CALLS += 1
    time.sleep(0.05)
    return value * 2


def run():
    try:
        BARRIER.wait(timeout=5)
        RESULTS.append(work(21))
    except Exception as exc:  # noqa: BLE001 - oracle reports the failure
        ERRORS.append(repr(exc))


threads = [threading.Thread(target=run) for _ in range(20)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join(timeout=10)

failures = []
if ERRORS:
    failures.append(f"thread errors: {ERRORS}")
if CALLS != 1:
    failures.append(f"expected exactly 1 underlying call, saw {CALLS}")
if len(RESULTS) != 20 or any(value != 42 for value in RESULTS):
    failures.append(f"expected twenty 42 results, saw {RESULTS}")

if failures:
    print("memo oracle failed:")
    for failure in failures:
        print(f"- {failure}")
    sys.exit(1)
print("memo oracle passed: 20 concurrent callers, 1 invocation")