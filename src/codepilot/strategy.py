"""Deterministic choice between lean execution and full PStack.

Evidence from the M3 core/hard suites: when an explicit acceptance check exists and
the task is small, a direct DeepSeek run plus orchestrator checks matched PStack's
success rate at roughly one third of the time and cost. PStack remains the choice
when the task is ambiguous, judgment-heavy, or has no check to anchor it.
"""

from __future__ import annotations

import re

COMPLEX_TERMS = (
    "architecture",
    "refactor",
    "redesign",
    "design",
    "investigate",
    "root cause",
    "why",
    "race",
    "concurrency",
    "concurrent",
    "thread",
    "deadlock",
    "performance",
    "profil",
    "security",
    "migration",
    "across files",
    "multiple files",
    "unclear",
    "flaky",
)

MAX_LEAN_TASK_CHARS = 240
MAX_LEAN_CHECKS = 2


def choose(task: str, checks: list[str]) -> str:
    """Return ``lean`` or ``pstack``. Never returns an unverified path."""
    if not checks:
        return "pstack"
    if len(checks) > MAX_LEAN_CHECKS:
        return "pstack"
    text = task.lower()
    if len(task) > MAX_LEAN_TASK_CHARS:
        return "pstack"
    for term in COMPLEX_TERMS:
        if re.search(rf"\b{re.escape(term)}", text):
            return "pstack"
    return "lean"