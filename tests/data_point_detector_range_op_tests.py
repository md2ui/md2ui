"""A range's two values are joined by a hyphen, an en dash or `to`, and by nothing else.

The operator was once a character class, ``[-–to]+``, so any run of those letters
joined two values: ``10ot20%`` and ``10tt20%`` read as ranges. It is now one of the
three, in any case (the detector matches case-insensitively), for every pattern that
reads a range: percentages, amounts, speeds and times.

An em dash (``10—20%``) is not a range operator: it reads as a number and a
percentage, the dash being a sentence break more often than a span.

Run with: uv run python tests/data_point_detector_range_op_tests.py
"""

from md2ui.pipeline.data_point_detector import DataPointDetector


def _read(text: str) -> list[tuple[str, str]]:
    return [
        (r["type"].value, r["matched"]) for r in DataPointDetector().detect_all(text)
    ]


def test_the_three_operators_join_a_range():
    for text, kind in (
        ("10-20%", "range"),
        ("10–20%", "range"),
        ("10 to 20%", "range"),
        ("10 TO 20%", "range"),
        ("$10-$20", "range"),
        ("30-50 mph", "rate"),
        ("9:00 AM - 5:00 PM", "time"),
    ):
        assert _read(text) == [(kind, text)], (text, _read(text))
    print(
        "  ✓  a hyphen, an en dash or `to` joins a range, in every pattern that reads one"
    )


def test_letters_of_the_operator_do_not():
    for text in ("10ot20%", "10tt20%", "10oo20%", "10--20%"):
        assert not [k for k, _ in _read(text) if k == "range"], (text, _read(text))
    print("  ✓  `10ot20%`, `10tt20%` and a doubled operator are not ranges")


def test_an_em_dash_is_not_a_range():
    assert _read("10—20%") == [("number", "10"), ("percentage", "20%")]
    print("  ✓  an em dash reads as a number and a percentage, not a range")


TESTS = [
    test_the_three_operators_join_a_range,
    test_letters_of_the_operator_do_not,
    test_an_em_dash_is_not_a_range,
]

if __name__ == "__main__":
    print("Range Operator Tests")
    print("=" * 50)
    failed = 0
    for test in TESTS:
        try:
            test()
        except Exception as e:
            print(f"  ✗  {test.__name__}: {e}")
            failed += 1
    print("=" * 50)
    if failed:
        print(f"{failed} test(s) FAILED.")
        raise SystemExit(1)
    print(f"All {len(TESTS)} tests passed.")
