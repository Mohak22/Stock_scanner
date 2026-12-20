# -*- coding: utf-8 -*-
"""
Created on Sun Dec 20 22:06:21 2026

@author: mohak
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from research.engine.feature_engine import (
    calculate_delivery_percentage_ratio,
    calculate_features,
    calculate_relative_volume,
    calculate_trend_state,
)

from research.engine.research_engine import (
    _make_feature_buckets,
    analyze_by_feature,
)

from research.engine.regime_engine import (
    calculate_market_regime,
)


# ==========================================================
# DELIVERY PERCENTAGE COMPARISON
# ==========================================================

def test_delivery_ratio_uses_latest_available_and_prior_five_average():

    values = pd.Series([
        20, 20, 20, 20, 20,
        40,
        90,
    ])

    result = calculate_delivery_percentage_ratio(
        values,
        period=5,
    )

    # Signal session index 6:
    # numerator = delivery at index 5 = 40
    # baseline = mean(index 0 through 4) = 20

    assert result.iloc[6] == pytest.approx(2.0)


def test_delivery_ratio_does_not_use_same_day_delivery():

    original = pd.Series([
        20, 20, 20, 20, 20,
        40, 50,
    ])

    changed = original.copy()
    changed.iloc[6] = 999

    original_result = calculate_delivery_percentage_ratio(
        original,
        period=5,
    )

    changed_result = calculate_delivery_percentage_ratio(
        changed,
        period=5,
    )

    assert original_result.iloc[6] == pytest.approx(
        changed_result.iloc[6]
    )


def test_delivery_ratio_preserves_missing_observations():

    values = pd.Series([
        20, 20, np.nan, 20, 20,
        40, 50,
    ])

    result = calculate_delivery_percentage_ratio(
        values,
        period=5,
    )

    assert pd.isna(result.iloc[6])


def test_delivery_ratio_isolated_by_symbol():

    dates = pd.bdate_range(
        "2024-01-01",
        periods=8,
    )

    data = pd.DataFrame({
        "SYMBOL": ["A"] * 8 + ["B"] * 8,
        "TIMESTAMP": list(dates) + list(dates),
        "CLOSE": [100] * 16,
        "DELIV_PER": (
            [20, 20, 20, 20, 20, 40, 40, 40]
            + [10, 10, 10, 10, 10, 20, 20, 20]
        ),
    })

    result = calculate_features(
        data,
        [{
            "type": "delivery_percentage_vs_average",
            "parameters": {"period": 5},
        }],
    )

    assert result.loc[
        6,
        "DELIVERY_PERCENTAGE_RATIO_5",
    ] == pytest.approx(2.0)

    assert result.loc[
        14,
        "DELIVERY_PERCENTAGE_RATIO_5",
    ] == pytest.approx(2.0)


# ==========================================================
# RELATIVE VOLUME
# ==========================================================

def test_relative_volume_20_excludes_current_session():

    values = pd.Series(
        [100] * 20 + [150]
    )

    result = calculate_relative_volume(
        values,
        period=20,
    )

    assert result.iloc[-1] == pytest.approx(1.5)


@pytest.mark.parametrize(
    "value,expected",
    [
        (0.89, "BELOW_0.9"),
        (0.90, "0.9_TO_1.5"),
        (1.49, "0.9_TO_1.5"),
        (1.50, "1.5_TO_2.0"),
        (2.00, "1.5_TO_2.0"),
        (2.01, "ABOVE_2.0"),
    ],
)
def test_relative_volume_bucket_boundaries(
    value,
    expected,
):

    result = _make_feature_buckets(
        pd.Series([value]),
        "RELATIVE_VOLUME_20",
    )

    assert result.iloc[0] == expected


# ==========================================================
# RSI BUCKETS
# ==========================================================

@pytest.mark.parametrize(
    "value,expected",
    [
        (29.9, "BELOW_30"),
        (30, "30_TO_40"),
        (39.9, "30_TO_40"),
        (40, "40_TO_50"),
        (50, "50_TO_60"),
        (60, "60_TO_70"),
        (70, "60_TO_70"),
        (70.1, "ABOVE_70"),
    ],
)
def test_stock_rsi_bucket_boundaries(
    value,
    expected,
):

    result = _make_feature_buckets(
        pd.Series([value]),
        "RSI_9",
    )

    assert result.iloc[0] == expected


def test_market_rsi_uses_three_wide_buckets():

    values = pd.Series([
        35,
        40,
        50,
        60,
        65,
    ])

    result = _make_feature_buckets(
        values,
        "MARKET_RSI_9",
    )

    assert result.tolist() == [
        "BELOW_40",
        "40_TO_60",
        "40_TO_60",
        "40_TO_60",
        "ABOVE_60",
    ]


# ==========================================================
# DELIVERY BUCKETS
# ==========================================================

def test_delivery_ratio_buckets():

    values = pd.Series([
        0.8,
        1.0,
        1.2,
    ])

    result = _make_feature_buckets(
        values,
        "DELIVERY_PERCENTAGE_RATIO_5",
    )

    assert result.tolist() == [
        "BELOW_AVERAGE",
        "AT_AVERAGE",
        "ABOVE_AVERAGE",
    ]


# ==========================================================
# TREND CLASSIFICATION
# ==========================================================

def test_trend_requires_sufficient_ema_history():

    close = pd.Series(
        range(100, 140)
    )

    result = calculate_trend_state(
        close,
        fast_period=10,
        slow_period=30,
    )

    assert pd.isna(result.iloc[28])
    assert result.iloc[29] == "UPTREND"


def test_trend_classification_is_causal():

    original = pd.Series(
        range(100, 140)
    )

    changed = original.copy()
    changed.iloc[35:] = [
        1000,
        900,
        800,
        700,
        600,
    ]

    original_trend = calculate_trend_state(original)
    changed_trend = calculate_trend_state(changed)

    pd.testing.assert_series_equal(
        original_trend.iloc[:35],
        changed_trend.iloc[:35],
    )


# ==========================================================
# MARKET CONTEXT
# ==========================================================

def test_market_regime_contains_rsi_and_trend():

    dates = pd.bdate_range(
        "2024-01-01",
        periods=60,
    )

    market = pd.DataFrame({
        "TIMESTAMP": dates,
        "CLOSE": np.linspace(100, 160, 60),
    })

    result = calculate_market_regime(market)

    expected_columns = {
        "MARKET_RSI_9",
        "MARKET_EMA_10",
        "MARKET_EMA_30",
        "MARKET_TREND",
        "MARKET_TRAILING_RETURN",
        "MARKET_REGIME",
    }

    assert expected_columns.issubset(
        set(result.columns)
    )

    assert result.iloc[-1]["MARKET_TREND"] == "UPTREND"
    assert pd.notna(result.iloc[-1]["MARKET_RSI_9"])


# ==========================================================
# FEATURE ANALYSIS / NET PERFORMANCE / SAMPLE QUALITY
# ==========================================================

def test_feature_analysis_reports_net_performance_and_sample_quality():

    count = 35

    signal_data = pd.DataFrame({
        "SYMBOL": ["ABC"] * count,
        "RSI_9": [55.0] * count,
        "RETURN_T1": [1.0] * count,
        "MARKET_RETURN_T1": [0.2] * count,
        "EXCESS_RETURN_T1": [0.8] * count,
        "NET_RETURN_T1": [0.7] * count,
        "NET_EXCESS_RETURN_T1": [0.5] * count,
        "STOCK_TREND": ["UPTREND"] * count,
        "MARKET_TREND": ["UPTREND"] * count,
        "MARKET_RSI_9": [55.0] * count,
    })

    result = analyze_by_feature(
        signal_data=signal_data,
        features=[{
            "type": "rsi",
            "parameters": {"period": 9},
        }],
        horizons=[1],
    )

    rsi_bucket = result["RSI_9"]["buckets"]["50_TO_60"]

    assert rsi_bucket["signal_count"] == 35
    assert rsi_bucket["sample_quality"] == "ADEQUATE"
    assert rsi_bucket["minimum_sample_size"] == 30

    assert (
        rsi_bucket["performance"]["T+1"]["average_return"]
        == pytest.approx(1.0)
    )

    assert (
        rsi_bucket["net_performance"]["T+1"]["average_return"]
        == pytest.approx(0.7)
    )


def test_low_sample_bucket_is_flagged():

    signal_data = pd.DataFrame({
        "SYMBOL": ["ABC"] * 10,
        "RSI_9": [55.0] * 10,
        "RETURN_T1": [1.0] * 10,
        "NET_RETURN_T1": [0.7] * 10,
    })

    result = analyze_by_feature(
        signal_data=signal_data,
        features=[{
            "type": "rsi",
            "parameters": {"period": 9},
        }],
        horizons=[1],
    )

    bucket = result["RSI_9"]["buckets"]["50_TO_60"]

    assert bucket["signal_count"] == 10
    assert bucket["sample_quality"] == "LOW_SAMPLE"