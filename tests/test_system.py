"""Tests for system probes and GPU capacity helpers."""

import pytest

from sovereign_code.system import models_to_evict


def test_small_model_needs_no_eviction():
    assert models_to_evict(7.0, [("other:9b", 3.0)], 18.0) == []


def test_big_model_evicts_every_resident():
    residents = [("qwen3.5:9b", 7.1), ("nomic-embed-text:latest", 0.3)]
    assert models_to_evict(19.0, residents, 18.0) == ["qwen3.5:9b", "nomic-embed-text:latest"]


def test_borderline_model_reserves_headroom():
    # 16.5 GB leaves less than the 2 GB reserve, so free the machine first.
    assert models_to_evict(16.5, [("qwen3.5:9b", 7.0)], 18.0) == ["qwen3.5:9b"]


def test_nothing_to_evict_when_idle():
    assert models_to_evict(19.0, [], 18.0) == []


def test_model_fits_after_evicting_existing_resident():
    """A target that fits in usable memory after evicting a resident."""
    # wired=18, reserve=2, usable=16
    # target=12GB, resident=10GB
    # available = 16 - 10 = -4 (over budget)
    # Need to evict to make room
    assert models_to_evict(12.0, [("big-model", 10.0)], 18.0) == ["big-model"]


def test_zero_size_resident_not_evicted():
    """Models with zero reported size are not included in eviction list."""
    # Even when eviction is needed, zero-size models aren't in the result
    result = models_to_evict(19.0, [("big", 10.0), ("zero", 0.0)], 18.0)
    assert result == ["big"]
    assert "zero" not in result


def test_custom_reserve_gb():
    """The reserve_gb parameter adjusts the minimum free memory requirement."""
    # With 1 GB reserve and target=15GB, wired=18GB
    # usable = 18 - 1 = 17GB
    # available = 17 - 3 (resident) = 14GB
    # target=15 > 14, so eviction needed
    assert models_to_evict(15.0, [("other", 3.0)], 18.0, reserve_gb=1.0) == ["other"]


def test_target_exactly_at_usable_limit():
    """Target exactly at the usable limit should trigger eviction."""
    # wired=18, reserve=2, usable=16
    # target=16, resident=0
    # target=16 is not < 16, so eviction needed
    # But no residents to evict
    assert models_to_evict(16.0, [], 18.0) == []


@pytest.mark.parametrize(
    ("target", "residents", "wired", "expected"),
    [
        (8.0, [], 18.0, []),
        (5.0, [], 18.0, []),
        (17.0, [], 18.0, []),  # 17 > 16 (usable), but no residents
        # Eviction returns residents sorted by size (largest first)
        (10.0, [("a", 3.0), ("b", 4.0)], 18.0, ["b", "a"]),
        (8.0, [("a", 3.0), ("b", 4.0)], 18.0, []),
    ],
)
def test_models_to_evict_scenarios(target, residents, wired, expected):
    assert models_to_evict(target, residents, wired) == expected


def test_models_to_evict_sorts_by_size_largest_first():
    """Eviction should return residents sorted by size (largest first).

    This minimizes the number of evictions needed by freeing the most
    memory per model.
    """
    # Multiple residents in arbitrary order
    residents = [
        ("small-model", 2.0),
        ("medium-model", 5.0),
        ("large-model", 8.0),
        ("tiny-model", 0.5),
    ]
    # Need to evict all to make room
    result = models_to_evict(15.0, residents, 10.0)
    # Should be sorted by size, largest first
    assert result == ["large-model", "medium-model", "small-model", "tiny-model"]
