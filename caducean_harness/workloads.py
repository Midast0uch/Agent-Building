"""Workload generators: parametrized, deterministic action-sequence emitters.

Each generator is a pure function (no LLM, no I/O) that yields (action, success)
tuples. Same (workload_name, seed) always produces the same sequence, enabling
exact A/B pairing with a counter control.

Tiered by task length:
  SHORT  — 5-15 steps   — single-edit tasks, micro-fixes
  MID    — 30-100 steps — typical coding session
  LONG   — 100-200 steps — multi-file refactors, long agent runs
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import IntEnum
from typing import Callable, Iterator, Tuple

from caducean_kernel import Action

Observation = Tuple[Action, bool]


class Tier(IntEnum):
    SHORT = 0
    MID = 1
    LONG = 2


@dataclass(frozen=True)
class WorkloadSpec:
    """A workload's metadata: how to generate it, how to score completion."""

    name: str
    tier: Tier
    length: int
    generator: Callable[[int, int], Iterator[Observation]]
    expected_x_y_ratio: Tuple[float, float]  # acceptable (lo, hi) for y/x
    expected_exit_within_steps: int  # fail if step_count > this
    natural_exit_required: bool  # if True, BUDGET exit = score 0


# ── SHORT tier (5-15 steps) ────────────────────────────────────────────


def short_burst(seed: int, length: int) -> Iterator[Observation]:
    """5-10 EXPAND, all success. Tests the engine exits NATURAL quickly."""
    rng = random.Random(seed)
    n = rng.randint(5, 10)
    for _ in range(n):
        yield (Action.EXPAND, True)


def recovery_short(seed: int, length: int) -> Iterator[Observation]:
    """25 steps: 5 EXPAND ok, 5 EXPAND fail, 5 EXPAND ok, 5 COMPRESS ok, 5 EXPAND ok."""
    for _ in range(5):
        yield (Action.EXPAND, True)
    for _ in range(5):
        yield (Action.EXPAND, False)
    for _ in range(5):
        yield (Action.EXPAND, True)
    for _ in range(5):
        yield (Action.COMPRESS, True)
    for _ in range(5):
        yield (Action.EXPAND, True)


def oscillating_short(seed: int, length: int) -> Iterator[Observation]:
    """12 steps alternating EXPAND/COMPRESS, all success."""
    for i in range(12):
        yield (Action.EXPAND if i % 2 == 0 else Action.COMPRESS, True)


# ── MID tier (30-100 steps) ─────────────────────────────────────────────


def balanced(seed: int, length: int) -> Iterator[Observation]:
    """50 steps, 50/50 expand/compress, all success."""
    rng = random.Random(seed)
    for _ in range(length):
        yield (Action.EXPAND if rng.random() < 0.5 else Action.COMPRESS, True)


def expand_heavy(seed: int, length: int) -> Iterator[Observation]:
    """50 steps, 90% EXPAND, 10% COMPRESS, all success."""
    rng = random.Random(seed)
    for _ in range(length):
        if rng.random() < 0.10:
            yield (Action.COMPRESS, True)
        else:
            yield (Action.EXPAND, True)


def compress_heavy(seed: int, length: int) -> Iterator[Observation]:
    """50 steps, 90% COMPRESS, 10% EXPAND, all success. Should hit COMPRESSED exit."""
    rng = random.Random(seed)
    for _ in range(length):
        if rng.random() < 0.10:
            yield (Action.EXPAND, True)
        else:
            yield (Action.COMPRESS, True)


def failure_storm(seed: int, length: int) -> Iterator[Observation]:
    """50 steps, ~80% failure rate. Tests Lyapunov recovery."""
    rng = random.Random(seed)
    for _ in range(length):
        success = rng.random() > 0.80
        action = Action.EXPAND if rng.random() < 0.5 else Action.COMPRESS
        yield (action, success)


def natural_completion(seed: int, length: int) -> Iterator[Observation]:
    """25 EXPAND, 25 COMPRESS, all success. Should hit NATURAL exit."""
    for _ in range(length // 2):
        yield (Action.EXPAND, True)
    for _ in range(length // 2):
        yield (Action.COMPRESS, True)


def circular_deadlock(seed: int, length: int) -> Iterator[Observation]:
    """50 EXPAND all FAIL. Pathological — should not get stuck."""
    for _ in range(length):
        yield (Action.EXPAND, False)


# ── LONG tier (100-200 steps) ───────────────────────────────────────────


def long_balanced(seed: int, length: int) -> Iterator[Observation]:
    """200 steps, 50/50, all success. Tests budget vs natural exit."""
    rng = random.Random(seed)
    for _ in range(length):
        yield (Action.EXPAND if rng.random() < 0.5 else Action.COMPRESS, True)


def long_expand_heavy(seed: int, length: int) -> Iterator[Observation]:
    """200 steps, 90% EXPAND, all success."""
    rng = random.Random(seed)
    for _ in range(length):
        if rng.random() < 0.10:
            yield (Action.COMPRESS, True)
        else:
            yield (Action.EXPAND, True)


def long_failure_storm(seed: int, length: int) -> Iterator[Observation]:
    """200 steps, ~80% failure rate."""
    rng = random.Random(seed)
    for _ in range(length):
        success = rng.random() > 0.80
        action = Action.EXPAND if rng.random() < 0.5 else Action.COMPRESS
        yield (action, success)


def long_natural_complete(seed: int, length: int) -> Iterator[Observation]:
    """100 EXPAND, 100 COMPRESS, all success. Should hit NATURAL exit."""
    for _ in range(length // 2):
        yield (Action.EXPAND, True)
    for _ in range(length // 2):
        yield (Action.COMPRESS, True)


# ── Registry ───────────────────────────────────────────────────────────

WORKLOADS: dict[str, WorkloadSpec] = {
    # SHORT
    "short_burst": WorkloadSpec(
        name="short_burst",
        tier=Tier.SHORT,
        length=8,
        generator=short_burst,
        expected_x_y_ratio=(0.0, 0.5),
        expected_exit_within_steps=12,
        natural_exit_required=True,
    ),
    "recovery_short": WorkloadSpec(
        name="recovery_short",
        tier=Tier.SHORT,
        length=25,
        generator=recovery_short,
        expected_x_y_ratio=(0.5, 1.5),
        expected_exit_within_steps=30,
        natural_exit_required=True,
    ),
    "oscillating_short": WorkloadSpec(
        name="oscillating_short",
        tier=Tier.SHORT,
        length=12,
        generator=oscillating_short,
        expected_x_y_ratio=(0.8, 1.2),
        expected_exit_within_steps=16,
        natural_exit_required=True,
    ),
    # MID
    "balanced": WorkloadSpec(
        name="balanced",
        tier=Tier.MID,
        length=50,
        generator=balanced,
        expected_x_y_ratio=(0.8, 1.2),
        expected_exit_within_steps=55,
        natural_exit_required=True,
    ),
    "expand_heavy": WorkloadSpec(
        name="expand_heavy",
        tier=Tier.MID,
        length=50,
        generator=expand_heavy,
        expected_x_y_ratio=(0.0, 0.4),
        expected_exit_within_steps=55,
        natural_exit_required=True,
    ),
    "compress_heavy": WorkloadSpec(
        name="compress_heavy",
        tier=Tier.MID,
        length=50,
        generator=compress_heavy,
        expected_x_y_ratio=(2.0, 5.0),
        expected_exit_within_steps=55,
        natural_exit_required=True,
    ),
    "failure_storm": WorkloadSpec(
        name="failure_storm",
        tier=Tier.MID,
        length=50,
        generator=failure_storm,
        expected_x_y_ratio=(0.5, 2.0),
        expected_exit_within_steps=60,
        natural_exit_required=False,
    ),
    "natural_completion": WorkloadSpec(
        name="natural_completion",
        tier=Tier.MID,
        length=50,
        generator=natural_completion,
        expected_x_y_ratio=(0.8, 1.2),
        expected_exit_within_steps=55,
        natural_exit_required=True,
    ),
    "circular_deadlock": WorkloadSpec(
        name="circular_deadlock",
        tier=Tier.MID,
        length=50,
        generator=circular_deadlock,
        expected_x_y_ratio=(0.0, 0.5),
        expected_exit_within_steps=60,
        natural_exit_required=False,
    ),
    # LONG
    "long_balanced": WorkloadSpec(
        name="long_balanced",
        tier=Tier.LONG,
        length=200,
        generator=long_balanced,
        expected_x_y_ratio=(0.8, 1.2),
        expected_exit_within_steps=220,
        natural_exit_required=True,
    ),
    "long_expand_heavy": WorkloadSpec(
        name="long_expand_heavy",
        tier=Tier.LONG,
        length=200,
        generator=long_expand_heavy,
        expected_x_y_ratio=(0.0, 0.4),
        expected_exit_within_steps=220,
        natural_exit_required=True,
    ),
    "long_failure_storm": WorkloadSpec(
        name="long_failure_storm",
        tier=Tier.LONG,
        length=200,
        generator=long_failure_storm,
        expected_x_y_ratio=(0.5, 2.0),
        expected_exit_within_steps=240,
        natural_exit_required=False,
    ),
    "long_natural_complete": WorkloadSpec(
        name="long_natural_complete",
        tier=Tier.LONG,
        length=200,
        generator=long_natural_complete,
        expected_x_y_ratio=(0.8, 1.2),
        expected_exit_within_steps=220,
        natural_exit_required=True,
    ),
}

# Default seeds for a batch (5 seeds per workload per the design)
DEFAULT_SEEDS: list[int] = [42, 137, 256, 1024, 7777]


def list_workloads(tier: Tier | None = None) -> list[str]:
    """Return workload names, optionally filtered by tier."""
    if tier is None:
        return list(WORKLOADS.keys())
    return [name for name, spec in WORKLOADS.items() if spec.tier == tier]
