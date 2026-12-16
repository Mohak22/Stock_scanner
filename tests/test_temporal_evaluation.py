
from __future__ import annotations

import pandas as pd
import pytest

from research.engine.feature_engine import calculate_features
from research.engine.temporal_evaluation import (
    TEMPORAL_CONVENTION,
    TemporalStage,
    evaluate_temporal_stage,
    generate_signal_mask,
)


def stock_data(dates, closes=None, symbol="ABC"):
    if closes is None:
        closes = list(range(100, 100 + len(dates)))

    return pd.DataFrame(
        {
            "SYMBOL": symbol,
            "TIMESTAMP": pd.to_datetime(dates),
            "CLOSE": closes,
        }
    )


def all_signals(data):
    return generate_signal_mask(
        data,
        [{"feature": "close", "operator": ">=", "value": 0}],
    )


def record_for(result, date):
    return result.loc[
        result["SIGNAL_DATE"] == pd.Timestamp(date)
    ].iloc[0]


def test_signal_date_close_is_entry_and_horizons_are_subsequent_sessions():
    dates = pd.bdate_range("2022-01-03", periods=8)
    data = stock_data(dates)

    result = evaluate_temporal_stage(
        data,
        all_signals(data),
        TemporalStage.create("development", dates[0], dates[-1]),
        [1, 3],
    )
    row = record_for(result, dates[0])

    assert row["SIGNAL_DATE"] == dates[0]
    assert row["ENTRY_DATE"] == dates[0]
    assert row["ENTRY_PRICE"] == 100
    assert row["OUTCOME_DATE_T1"] == dates[1]
    assert row["OUTCOME_DATE_T3"] == dates[3]
    assert row["OUTCOME_ELIGIBLE_T1"]
    assert row["OUTCOME_ELIGIBLE_T3"]
    assert row["RETURN_T1"] == pytest.approx((101 / 100 - 1) * 100)
    assert row["RETURN_T3"] == pytest.approx((103 / 100 - 1) * 100)
    assert TEMPORAL_CONVENTION["horizon_anchor"] == "signal_date"
    assert TEMPORAL_CONVENTION["entry_price_basis"] == "CLOSE"


def test_t1_crossing_stage_boundary_is_ineligible():
    dates = pd.bdate_range("2022-12-26", periods=7)
    data = stock_data(dates)
    stage = TemporalStage.create(
        "development",
        dates[0],
        dates[2],
    )

    row = record_for(
        evaluate_temporal_stage(data, all_signals(data), stage, [1]),
        dates[2],
    )

    assert row["ENTRY_DATE"] == dates[2]
    assert row["OUTCOME_DATE_T1"] == dates[3]
    assert not row["OUTCOME_ELIGIBLE_T1"]
    assert row["OUTCOME_STATUS_T1"] == "OUTCOME_OUTSIDE_STAGE"
    assert pd.isna(row["RETURN_T1"])


def test_t5_crossing_stage_boundary_is_ineligible():
    dates = pd.bdate_range("2022-12-20", periods=9)
    data = stock_data(dates)
    stage = TemporalStage.create(
        "development",
        dates[0],
        dates[5],
    )

    row = record_for(
        evaluate_temporal_stage(data, all_signals(data), stage, [5]),
        dates[1],
    )

    assert row["OUTCOME_DATE_T5"] == dates[6]
    assert row["OUTCOME_STATUS_T5"] == "OUTCOME_OUTSIDE_STAGE"
    assert not row["OUTCOME_ELIGIBLE_T5"]


def test_t10_crossing_holdout_boundary_is_ineligible():
    dates = pd.bdate_range("2024-12-02", periods=14)
    data = stock_data(dates)
    stage = TemporalStage.create(
        "final_holdout",
        dates[0],
        dates[11],
    )

    row = record_for(
        evaluate_temporal_stage(data, all_signals(data), stage, [10]),
        dates[2],
    )

    assert row["OUTCOME_DATE_T10"] == dates[12]
    assert row["OUTCOME_STATUS_T10"] == "OUTCOME_OUTSIDE_STAGE"
    assert not row["OUTCOME_ELIGIBLE_T10"]


def test_horizons_are_independently_eligible():
    dates = pd.bdate_range("2023-01-02", periods=8)
    data = stock_data(dates)
    stage = TemporalStage.create(
        "development",
        dates[0],
        dates[3],
    )

    row = record_for(
        evaluate_temporal_stage(
            data,
            all_signals(data),
            stage,
            [1, 5],
        ),
        dates[0],
    )

    assert row["OUTCOME_ELIGIBLE_T1"]
    assert not row["OUTCOME_ELIGIBLE_T5"]
    assert row["OUTCOME_STATUS_T5"] == "OUTCOME_OUTSIDE_STAGE"


def test_missing_symbol_sessions_use_next_available_observation():
    dates = pd.to_datetime(
        ["2024-01-02", "2024-01-03", "2024-01-08", "2024-01-09"]
    )
    data = stock_data(dates)

    row = record_for(
        evaluate_temporal_stage(
            data,
            all_signals(data),
            TemporalStage.create("development", dates[0], dates[-1]),
            [1],
        ),
        dates[0],
    )

    assert row["ENTRY_DATE"] == dates[0]
    assert row["OUTCOME_DATE_T1"] == dates[1]
    assert row["OUTCOME_DATE_T1"] > row["ENTRY_DATE"]


def test_entry_and_outcome_dates_follow_signal_in_order():
    dates = pd.bdate_range("2024-02-01", periods=5)
    data = stock_data(dates)

    row = record_for(
        evaluate_temporal_stage(
            data,
            all_signals(data),
            TemporalStage.create("development", dates[0], dates[-1]),
            [1],
        ),
        dates[0],
    )

    assert row["SIGNAL_DATE"] == row["ENTRY_DATE"]
    assert row["ENTRY_DATE"] < row["OUTCOME_DATE_T1"]


def test_future_data_does_not_change_prior_feature_values_or_signals():
    dates = pd.bdate_range("2024-03-01", periods=7)
    original = stock_data(dates, [100, 101, 102, 103, 104, 105, 106])
    changed = original.copy()
    changed.loc[changed.index >= 5, "CLOSE"] = [1000, 1]

    original_features = calculate_features(
        original,
        [{"type": "return", "period": 1}],
    )
    changed_features = calculate_features(
        changed,
        [{"type": "return", "period": 1}],
    )
    condition = [
        {"feature": "return", "period": 1, "operator": ">", "value": 0}
    ]

    pd.testing.assert_series_equal(
        original_features.loc[:4, "RETURN_1"],
        changed_features.loc[:4, "RETURN_1"],
    )

    assert generate_signal_mask(
        original_features, condition
    ).iloc[:5].equals(
        generate_signal_mask(changed_features, condition).iloc[:5]
    )


def test_feature_warmup_does_not_create_early_signal():
    dates = pd.bdate_range("2024-04-01", periods=5)
    features = calculate_features(
        stock_data(dates),
        [{"type": "sma", "period": 3}],
    )
    mask = generate_signal_mask(
        features,
        [{"feature": "sma", "period": 3, "operator": ">", "value": 0}],
    )

    assert not mask.iloc[0]
    assert not mask.iloc[1]
    assert mask.iloc[2]


def test_benchmark_uses_signal_date_close_and_same_horizon():
    dates = pd.bdate_range("2024-05-01", periods=6)
    data = stock_data(dates)
    market = pd.DataFrame(
        {
            "TIMESTAMP": dates,
            "MARKET_CLOSE": [200, 202, 204, 206, 208, 210],
        }
    )

    row = record_for(
        evaluate_temporal_stage(
            data,
            all_signals(data),
            TemporalStage.create("development", dates[0], dates[-1]),
            [1],
            market,
        ),
        dates[0],
    )

    assert row["MARKET_ENTRY_DATE_T1"] == dates[0]
    assert row["MARKET_OUTCOME_DATE_T1"] == dates[1]
    assert row["MARKET_OUTCOME_STATUS_T1"] == "COMPLETE"
    assert row["MARKET_RETURN_T1"] == pytest.approx((202 / 200 - 1) * 100)


def test_temporal_evaluation_has_no_hard_coded_2025_cutoff():
    dates = pd.bdate_range("2026-01-05", periods=5)
    data = stock_data(dates)

    row = record_for(
        evaluate_temporal_stage(
            data,
            all_signals(data),
            TemporalStage.create("final_holdout", dates[0], dates[-1]),
            [1],
        ),
        dates[0],
    )

    assert row["STAGE"] == "final_holdout"
    assert row["OUTCOME_ELIGIBLE_T1"]


def test_benchmark_aligns_to_actual_stock_outcome_date():
    stock_dates = pd.to_datetime(
        ["2024-05-01", "2024-05-03", "2024-05-06"]
    )
    data = stock_data(stock_dates, [100, 110, 120])

    market = pd.DataFrame(
        {
            "TIMESTAMP": pd.bdate_range(
                "2024-05-01", periods=4
            ),
            "MARKET_CLOSE": [200, 202, 220, 230],
        }
    )

    result = evaluate_temporal_stage(
        data,
        all_signals(data),
        TemporalStage.create(
            "development", stock_dates[0], stock_dates[-1]
        ),
        [1],
        market,
    )

    row = record_for(result, stock_dates[0])

    assert row["OUTCOME_DATE_T1"] == pd.Timestamp("2024-05-03")
    assert row["MARKET_OUTCOME_DATE_T1"] == row["OUTCOME_DATE_T1"]
    assert row["MARKET_OUTCOME_STATUS_T1"] == "COMPLETE"
    assert row["MARKET_RETURN_T1"] == pytest.approx(
        (220 / 200 - 1) * 100
    )
    assert row["EXCESS_RETURN_T1"] == pytest.approx(
        (110 / 100 - 1) * 100 - (220 / 200 - 1) * 100
    )

def test_relative_volume_uses_only_previous_sessions():
    from research.engine.feature_engine import calculate_relative_volume

    volume = pd.Series([100, 100, 100, 200, 100])

    result = calculate_relative_volume(
        volume,
        period=2,
    )

    assert pd.isna(result.iloc[0])
    assert pd.isna(result.iloc[1])
    assert result.iloc[2] == pytest.approx(1.0)
    assert result.iloc[3] == pytest.approx(2.0)
    assert result.iloc[4] == pytest.approx(2 / 3)


def test_relative_volume_isolated_by_symbol():
    data = pd.DataFrame({
        "SYMBOL": ["A", "A", "A", "B", "B", "B"],
        "TIMESTAMP": pd.date_range("2024-01-01", periods=3).tolist()
                     + pd.date_range("2024-01-01", periods=3).tolist(),
        "CLOSE": [100] * 6,
        "TOTTRDQTY": [100, 100, 200, 1000, 1000, 500],
    })

    result = calculate_features(
        data,
        [{
            "type": "relative_volume",
            "parameters": {"period": 2},
        }],
    )

    assert result.loc[2, "RELATIVE_VOLUME_2"] == pytest.approx(2.0)
    assert result.loc[5, "RELATIVE_VOLUME_2"] == pytest.approx(0.5)


def test_feature_column_resolution_supports_parameterized_features():
    from research.engine.research_engine import _resolve_feature_column

    data = pd.DataFrame({
        "RSI_14": [30, 40],
        "RELATIVE_VOLUME_20": [1.2, 1.5],
    })

    assert _resolve_feature_column(
        data,
        {"type": "rsi", "parameters": {"period": 14}},
    ) == "RSI_14"

    assert _resolve_feature_column(
        data,
        {"type": "relative_volume", "parameters": {"period": 20}},
    ) == "RELATIVE_VOLUME_20"