"""v3 analysis tests on synthetic fixtures only; no real Radar data is analysed."""

import numpy as np
import pytest

from scripts.v3 import analyze


def test_backtest_trips_rebaselines_and_holds():
    # Arrange
    coverage = [60.0] * 13 + [52.0] * 13 + [53.0] * 13 + [52.5] * 12

    # Act
    drift = analyze.backtest(coverage)

    # Assert
    assert [b["decision"] for b in drift["boundaries"]] == ["TRIP", "HOLD", "HOLD"]
    assert drift["boundaries"][0]["rebaselined"] is True
    assert drift["final_baseline_mean"] == 52.0
    assert drift["total_drift_pp"] == 8.0


def test_backtest_hold_keeps_baseline():
    # Arrange
    coverage = [60.0] * 13 + [55.1] * 13 + [50.0] * 13 + [50.0] * 12

    # Act
    drift = analyze.backtest(coverage)

    # Assert
    # Q2 drops 4.9 (hold, baseline stays 60); Q3 drops 10 against 60 -> trip.
    assert [b["decision"] for b in drift["boundaries"]] == ["HOLD", "TRIP", "HOLD"]
    assert drift["boundaries"][1]["baseline_mean"] == 60.0


def test_change_points_map_weeks_to_dates():
    # Arrange
    radar = analyze.synthetic_radar()

    # Act
    cps = analyze.date_change_points(radar)

    # Assert
    assert all(cp["start"] >= "2026-01-01" for cp in cps["change_points"])
    assert all(
        {"week", "start", "aligned_events"} == set(cp) for cp in cps["change_points"]
    )
    assert analyze.IN_SAMPLE_WEEKS + 1 <= min(
        cp["week"] for cp in cps["change_points"]
    )


def test_operator_endpoints_detect_opposing_pair():
    # Arrange
    radar = analyze.synthetic_radar()

    # Act
    op = analyze.operator_endpoints(radar)

    # Assert
    assert op["agents"]["ClaudeBot"]["delta_out_minus_in"] < 0
    assert op["agents"]["Claude-SearchBot"]["delta_out_minus_in"] > 0
    assert op["share_pearson_r_nominal"] < 0
    assert abs(op["pair_total_mean_out_sample_weeks_14_51"] - 22.0) < 0.2


def test_compare_overlap_reports_divergence_and_self_identity():
    # Arrange
    data, other = analyze.synthetic_radar(), analyze.synthetic_radar(seed=1)

    # Act
    self_overlap = analyze.compare_overlap(data, data)
    divergent = analyze.compare_overlap(data, other)

    # Assert
    assert self_overlap["changed_weeks"] == 0
    assert self_overlap["identical_week_agent_pairs"] == 7 * 51
    assert divergent["changed_weeks"] > 0
    assert all(
        {"changed_agents", "max_abs_diff", "start"} == set(week)
        for week in divergent["per_changed_week"]
    )


def test_sealed_run_refuses_dirty_inputs_on_synthetic_radar():
    # Arrange / Act / Assert
    radar = analyze.synthetic_radar()
    with pytest.raises(analyze.fetch.FetchError):
        analyze.operator_endpoints({"series": {}, "weeks": radar["weeks"]})
