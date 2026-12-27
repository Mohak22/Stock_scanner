# -*- coding: utf-8 -*-
"""
Created on Sun Dec 27 16:20:30 2026

@author: mohak
"""

import pandas as pd

from analysis.calculators.return_calculator import (
    calculate_returns,
)


def test_weekly_analysis_includes_managed_exit_and_seven_day_return():

    dates = pd.to_datetime([
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
        "2026-12-07",
        "2026-12-08",
    ])

    stock_prices = pd.DataFrame({
        "Date": dates,
        "Open": [
            100,
            103,
            104,
            105,
            104,
            106,
        ],
        "High": [
            101,
            105,
            106,
            107,
            106,
            108,
        ],
        "Low": [
            99,
            99,
            103,
            104,
            103,
            105,
        ],
        "Close": [
            100,
            104,
            105,
            106,
            105,
            107,
        ],
    })

    nifty_prices = pd.DataFrame({
        "Date": dates,
        "Open": [
            200,
            201,
            202,
            203,
            204,
            205,
        ],
        "High": [
            201,
            202,
            203,
            204,
            205,
            206,
        ],
        "Low": [
            199,
            200,
            201,
            202,
            203,
            204,
        ],
        "Close": [
            200,
            201,
            202,
            203,
            204,
            205,
        ],
    })

    recommendations = pd.DataFrame([
        {
            "stock_symbol": "ABC",
            "recommendation_date": "2026-12-01",
            "entry_close_price": 100.0,
        }
    ])

    result = calculate_returns(
        recommendations_df=recommendations,
        historical_prices={
            "ABC": stock_prices,
        },
        nifty_prices=nifty_prices,
    )

    assert len(result) == 1

    row = result.iloc[0]

    assert row["managed_exit_date"] == "2026-12-02"

    assert row["managed_exit_reason"] == "trailing_sl"

    assert row["managed_exit_price"] == 101.97

    assert row["return_7d_pct"] is not None

    assert "return_14d_pct" not in result.columns