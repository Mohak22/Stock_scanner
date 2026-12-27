# -*- coding: utf-8 -*-
"""
Created on Sun Dec 27 18:25:59 2026

@author: mohak
"""

from __future__ import annotations

import pandas as pd

from strategies.pic_5_rsi_30_40 import strategy


def _make_history(
    last_session_jump: float,
) -> pd.DataFrame:
    """Create a declining close series followed by a final-session jump."""

    closes = [
        100.0 - index
        for index in range(10)
    ]

    closes.append(
        closes[-1] * (1.0 + last_session_jump / 100.0)
    )

    dates = pd.bdate_range(
        "2026-01-01",
        periods=len(closes),
    )

    return pd.DataFrame(
        {
            "SYMBOL": ["TEST"] * len(closes),
            "TIMESTAMP": dates,
            "CLOSE": closes,
        }
    )


def test_pic5_uses_research_hypothesis_periods_and_thresholds():

    assert strategy.STRATEGY_NAME == "PIC_5 - RSI_30_40"

    assert strategy.RSI_PERIOD == 9

    assert strategy.RETURN_PERIOD == 1

    assert strategy.RETURN_THRESHOLD == 5.0

    assert strategy.RSI_LOWER_BOUND == 30.0

    assert strategy.RSI_UPPER_BOUND == 40.0


def test_signal_requires_return_above_5_and_rsi_between_30_and_40():

    qualified = _make_history(5.5)

    return_only = _make_history(8.0)

    rsi_only = _make_history(4.5)

    qualified["SYMBOL"] = "QUALIFIED"

    return_only["SYMBOL"] = "RSI_TOO_HIGH"

    rsi_only["SYMBOL"] = "RETURN_TOO_LOW"

    history = pd.concat(
        [
            qualified,
            return_only,
            rsi_only,
        ],
        ignore_index=True,
    )

    candidates, signal_date = (
        strategy._calculate_pic5_signals(
            history
        )
    )

    assert signal_date == pd.Timestamp(
        qualified["TIMESTAMP"].max()
    )

    assert candidates["SYMBOL"].tolist() == [
        "QUALIFIED"
    ]

    assert candidates.iloc[0]["RETURN_1"] > 5.0

    assert (
        30.0
        <= candidates.iloc[0]["RSI_9"]
        <= 40.0
    )


def test_empty_csv_is_saved_with_headers(
    tmp_path,
    monkeypatch,
):

    monkeypatch.setattr(
        strategy,
        "STRATEGIES_FOLDER",
        tmp_path,
    )

    empty = pd.DataFrame(
        columns=strategy.OUTPUT_COLUMNS
    )

    output_path = strategy._save_output_frame(
        dataframe=empty,
        recommendation_date=pd.Timestamp(
            "2026-01-15"
        ).date(),
    )

    saved = pd.read_csv(
        output_path
    )

    assert saved.empty

    assert saved.columns.tolist() == (
        strategy.OUTPUT_COLUMNS
    )