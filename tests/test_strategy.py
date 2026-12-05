from codepilot import strategy


def test_lean_for_short_task_with_checks():
    assert strategy.choose("Fix add()", ["python3 -m unittest -q"]) == "lean"


def test_pstack_without_checks():
    assert strategy.choose("Make it better", []) == "pstack"


def test_pstack_for_judgment_terms():
    assert strategy.choose("Investigate why the thread race happens", ["pytest"]) == "pstack"
    assert strategy.choose("Refactor the module", ["pytest"]) == "pstack"


def test_pstack_for_long_task_or_many_checks():
    assert strategy.choose("x" * 300, ["pytest"]) == "pstack"
    assert strategy.choose("Fix it", ["a", "b", "c"]) == "pstack"