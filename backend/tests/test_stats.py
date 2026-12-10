import pytest
from scipy.stats import chi2_contingency

from app.analytics.stats import evaluate_experiment, required_sample_size, two_proportion_test


def test_ztest_matches_chi_square_reference():
    t = two_proportion_test(200, 4000, 250, 4000)
    _, p, _, _ = chi2_contingency([[200, 3800], [250, 3750]], correction=False)
    assert t["p_value"] == pytest.approx(p, rel=1e-9)
    assert t["relative_lift"] == pytest.approx(0.25)
    assert t["ci_low"] < t["absolute_diff"] < t["ci_high"]


def test_required_sample_size_known_value():
    # 10% -> 12% (20% relative), alpha 0.05 two-sided, power 0.8 (Fleiss, no continuity correction)
    assert required_sample_size(0.10, 0.20) == 3841


def test_required_sample_size_invalid_inputs():
    assert required_sample_size(0, 0.1) is None
    assert required_sample_size(0.1, 0) is None


def test_higher_rate_alone_is_not_a_win():
    r = evaluate_experiment(5, 120, 9, 120, mde_relative=0.1)
    assert r["variant"]["rate_pct"] > r["control"]["rate_pct"]
    assert r["decision"] == "inconclusive"


def test_significant_but_underpowered_is_inconclusive():
    r = evaluate_experiment(100, 1000, 140, 1000, mde_relative=0.05)
    assert r["statistically_significant"] and not r["adequately_powered"]
    assert r["decision"] == "inconclusive"


def test_supported_and_not_supported():
    assert evaluate_experiment(500, 10000, 600, 10000, mde_relative=0.2)["decision"] == "supported"
    assert evaluate_experiment(600, 10000, 480, 10000, mde_relative=0.1)["decision"] == "not_supported"
    assert evaluate_experiment(2000, 80000, 2010, 80000, mde_relative=0.1)["decision"] == "not_supported"


def test_invalid_counts_raise():
    with pytest.raises(ValueError):
        two_proportion_test(10, 5, 1, 5)
    with pytest.raises(ValueError):
        two_proportion_test(1, 0, 1, 5)


def test_report_is_json_native():
    import json

    json.dumps(evaluate_experiment(500, 10000, 600, 10000))


def test_adequacy_uses_pre_registered_plan():
    # Observed control rate a hair lower than planned would demand a few more visitors;
    # a test that reached its pre-planned n must still count as adequately powered.
    no_plan = evaluate_experiment(6348, 480063, 6862, 480063, mde_relative=0.05)
    planned = evaluate_experiment(6348, 480063, 6862, 480063, mde_relative=0.05, planned_sample_size=480063)
    assert planned["adequately_powered"] and planned["decision"] == "supported"
    assert planned["sample_size_source"] == "pre-registered plan"
    assert no_plan["sample_size_source"] == "computed from observed control rate"
