"""Shared pytest fixtures for the harness tests."""

import sys
from pathlib import Path

# Make the kernel importable
_KERNEL_SRC = Path(__file__).resolve().parents[2] / "caducean_kernel" / "src"
_HARNESS_ROOT = Path(__file__).resolve().parents[1]
for p in (str(_KERNEL_SRC), str(_HARNESS_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest

from caducean_harness.workloads import WORKLOADS, Tier, DEFAULT_SEEDS


@pytest.fixture
def output_dir(tmp_path):
    return tmp_path / "harness_output"


@pytest.fixture
def all_workload_names():
    return list(WORKLOADS.keys())


@pytest.fixture
def short_workload_names():
    return [n for n, s in WORKLOADS.items() if s.tier == Tier.SHORT]


@pytest.fixture
def default_seeds():
    return DEFAULT_SEEDS
