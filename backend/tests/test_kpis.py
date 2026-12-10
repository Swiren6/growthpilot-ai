import math
from decimal import Decimal

import pytest

from app.analytics.kpis import compute_kpis, conversion_rate, cpc, cpl, ctr, roas, safe_divide


def test_formulas_match_definitions():
    assert ctr(25, 1000) == 2.5  # clicks / impressions x 100
    assert cpc(50, 25) == 2.0  # spend / clicks
    assert cpl(100, 4) == 25.0  # spend / leads
    assert conversion_rate(3, 60) == 5.0  # conversions / clicks x 100
    assert roas(450, 150) == 3.0  # revenue / spend


@pytest.mark.parametrize("den", [0, 0.0, None, float("nan"), float("inf")])
def test_zero_or_missing_denominator_is_none(den):
    assert safe_divide(10, den) is None
    assert ctr(10, den) is None
    assert roas(10, den) is None


@pytest.mark.parametrize("num", [None, float("nan"), "abc"])
def test_missing_numerator_is_none(num):
    assert safe_divide(num, 10) is None


def test_zero_numerator_is_zero_not_none():
    assert conversion_rate(0, 100) == 0.0
    assert roas(0, 100) == 0.0


def test_decimal_inputs_supported():
    assert cpc(Decimal("10.50"), 3) == 3.5


def test_compute_kpis_all_keys_and_rounding():
    k = compute_kpis({"impressions": 3, "clicks": 1, "spend": 1, "leads": 3, "conversions": 1, "revenue": 2})
    assert set(k) == {"ctr", "cpc", "cpl", "conversion_rate", "roas"}
    assert k["ctr"] == 33.3333
    assert k["cpl"] == 0.3333
    assert not any(isinstance(v, float) and (math.isnan(v) or math.isinf(v)) for v in k.values())


def test_compute_kpis_empty_dict():
    assert all(v is None for v in compute_kpis({}).values())
