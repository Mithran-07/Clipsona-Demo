"""Check authored feasible durations and exhaustively enumerate tiny overlapping intervals."""

from functools import cache
from random import Random
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from cutback.v2.planning.allocation import capacity_ranges
from cutback.v2.planning.contracts import Preferences
from shot_scheduling_benchmark import CASES, Case, evaluate


@pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])
def test_qualified_schedule(case):
    result = evaluate(case)
    if case.name == "balanced":
        assert result["median"] == 24
    if case.name in {"rapid", "slow"}:
        assert result["shots"] == (60 if case.name == "rapid" else 12)


@pytest.mark.parametrize("value", [0, 901, -1, True, 2.5])
def test_hold_bounds(value):
    with pytest.raises(ValidationError):
        Preferences(preferred_hold_frames=value)


def test_small_overlap_oracle():
    rng = Random(40702)
    for _ in range(100):
        # 2 picture clocks of 5 positions each, including independent audio prices.
        pool, keys, allowed = [], {}, []
        prefs = Preferences(source_gain=500, source_audio=rng.choice(["mute", "retain"]))
        budget, goal = rng.randint(1, 7), rng.randint(1, 10)
        for i in range(rng.randint(1, 6)):
            group = rng.randrange(2)
            c = SimpleNamespace(asset_id=str(i), has_audio=bool(rng.randrange(2)))
            left = rng.randrange(5)
            right = rng.randint(left + 1, 5)
            cost = 1 + (1 + int(prefs.source_audio == "mute") if c.has_audio else 0)
            keys[c.asset_id] = group
            pool.append((c, left, right, 0, 0))
            for a in range(left, right):
                for b in range(a + 1, right + 1):
                    mask = ((1 << (b - a)) - 1) << (5 * group + a)
                    allowed.append((mask, cost))

        @cache
        def search(used, money, allowed=tuple(allowed)):
            return max(
                [
                    used.bit_count(),
                    *(
                        search(used | mask, money - price)
                        for mask, price in allowed
                        if price <= money and not mask & used
                    ),
                ]
            )

        optimum = min(goal, search(0, budget))
        selected = capacity_ranges(pool, keys, prefs, budget, goal)
        occupied = set()
        spent = 0
        for c, a, b, _, _ in selected:
            _, left, right, _, _ = pool[int(c.asset_id)]
            assert left <= a < b <= right
            cells = {(keys[c.asset_id], i) for i in range(a, b)}
            assert not cells & occupied
            occupied.update(cells)
            spent += 1 + int(c.has_audio) * (1 + int(prefs.source_audio == "mute"))
        assert spent <= budget and min(goal, len(occupied)) == optimum
        search.cache_clear()


def test_hold_absorbs_tiny_tail_but_allows_short_originals():
    tail = evaluate(Case("balanced_tail", 31, (15,), options={"preferred_hold_frames": 15}))
    assert tail["distribution"] == {15: 1, 16: 1}
    short = evaluate(Case("short_hold", 9, (15,), ((4,), (5,)), options={"preferred_hold_frames": 24}))
    assert short["distribution"] == {4: 1, 5: 1}


def test_pulses_after_offset_only_score_inside_music():
    # Music lasts 120 frames; offset 118 leaves two active frames. The cut
    # at output frame 3 is close to the pulse at 1 but outside the bed.
    case = Case(
        "late_music",
        10,
        (3,),
        options={"include_music": True, "music_offset": 118, "align_pulses": True},
        pulses=(119,),
    )
    result = evaluate(case)
    assert result["pulse_distances"] == [0] and any("silent" in w for w in result["warnings"])
