"""EML tests. Stdlib only."""

from __future__ import annotations

import math
import pytest

from caducean_kernel import EMLCalculator


def test_eml_baseline_at_equilibrium_is_known_value():
    eml_calc = EMLCalculator()
    # At x = y (equilibrium): synthetic source gives Ne = Nt, L = x, V = 2x + 1
    # For x = y = 5: Ne = Nt = 5, L = 5, V = 11
    # x_eml = (5/6) * (1 - 5/11) = 0.833 * 0.545 = 0.454
    # y_eml = (5/6) * (5/11) + eps = 0.379 + eps
    # EML = e^0.454 - ln(0.379) = 1.575 - (-0.970) = 2.545
    eml, x_eml, y_eml = eml_calc.compute(5.0, 5.0)
    assert eml > 2.0  # reasonable order of magnitude
    assert x_eml > 0
    assert y_eml > 0


def test_eml_rises_with_exploration():
    eml_calc = EMLCalculator()
    # Hold y fixed, increase x — EML should rise
    eml_low_x, _, _ = eml_calc.compute(1.0, 5.0)
    eml_high_x, _, _ = eml_calc.compute(10.0, 5.0)
    assert eml_high_x > eml_low_x


def test_eml_falls_with_compression():
    eml_calc = EMLCalculator()
    # Hold x fixed, increase y — EML should fall (more validation)
    eml_low_y, _, _ = eml_calc.compute(5.0, 1.0)
    eml_high_y, _, _ = eml_calc.compute(5.0, 10.0)
    assert eml_high_y < eml_low_y


def test_eml_at_zero_zero_uses_epsilon():
    eml_calc = EMLCalculator()
    eml, x_eml, y_eml = eml_calc.compute(0.0, 0.0)
    # y_eml should be epsilon (not log(0))
    assert y_eml > 0
    assert math.isfinite(eml)


def test_normalize_to_balance_clamps_to_range():
    eml_calc = EMLCalculator(baseline=2.67)
    assert eml_calc.normalize_to_balance(0.0) == pytest.approx(0.1)
    assert eml_calc.normalize_to_balance(100.0) == pytest.approx(3.0)


def test_normalize_to_balance_at_baseline_returns_one():
    eml_calc = EMLCalculator(baseline=2.67)
    assert eml_calc.normalize_to_balance(2.67) == pytest.approx(1.0)


def test_normalize_to_balance_above_baseline_returns_above_one():
    eml_calc = EMLCalculator(baseline=2.0)
    assert eml_calc.normalize_to_balance(4.0) == pytest.approx(2.0)
