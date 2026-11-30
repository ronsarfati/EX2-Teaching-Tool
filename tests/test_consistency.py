"""D7 rule with the D42 margin: boundary rows of the test strategy plus an integer oracle (FR-1.16)."""
import dataclasses

import pytest

from app.services.consistency import ConsistencyResult


def label(n: int, d: int) -> str:
    return ConsistencyResult.evaluate(n, d).label()


@pytest.mark.parametrize("n, anomaly, consistent", [
    (45, [38, 51], [39, 50]),  # D42 example: 45 - max(6, 5) = 39 .. 50
    (20, [13, 25], [14, 24]),  # D42 example: 14..24 (both floors apply)
    (30, [23, 35], [24, 34]),  # D42 example: 24..34
    (10, [3, 15], [4, 14]),  # D42 example: 4..14
    (2, [7], [0, 1, 6]),  # D42 example: -4..6, so 2 check-ins / 1 face is consistent
    (0, [5], [0, 4]),
    (1, [6], [0, 5]),
    (8, [1, 13], [2, 12]),
    (40, [33, 45], [34, 44]),
    (41, [34, 47], [35, 46]),
    (46, [39, 52], [40, 51]),
    (47, [40, 53], [41, 52]),
    (60, [53, 67], [54, 66]),  # 10 % of 60 = 6 exactly, equal to the missing floor
    (61, [53, 69], [54, 68]),  # ceil(6.1) = 7: the ratio takes over both floors
])
def test_boundaries(n, anomaly, consistent):
    assert [label(n, d) for d in anomaly] == ["anomaly"] * len(anomaly)
    assert [label(n, d) for d in consistent] == ["consistent"] * len(consistent)


def test_bounds_for_45():
    result = ConsistencyResult.evaluate(45, 40)
    assert (result.lower, result.upper, result.consistent) == (39, 50, True)


def test_integer_oracle():
    for n in range(0, 201):
        lower = n - max(6, -(-10 * n // 100))
        upper = n + max(4, -(-10 * n // 100))
        for d in range(0, n + 31):
            assert ConsistencyResult.evaluate(n, d).consistent == (lower <= d <= upper), (n, d)


def test_result_is_frozen():
    with pytest.raises(dataclasses.FrozenInstanceError):
        ConsistencyResult.evaluate(10, 10).d = 3
