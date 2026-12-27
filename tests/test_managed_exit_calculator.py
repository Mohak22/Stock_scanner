# -*- coding: utf-8 -*-
"""
Created on Sun Dec 27 16:19:31 2026

@author: mohak
"""

import pandas as pd
import pytest

from analysis.calculators.managed_exit_calculator import (
    calculate_managed_exit,
)


def make_prices(
    rows,
    start="2024-01-02",
):
    dates = pd.bdate_range(
        start,
        periods=len(rows),
    )

    return pd.DataFrame(
        [
            {
                "Date": current_date,
                **row,
            }
            for current_date, row
            in zip(dates, rows)
        ]
    )


def test_initial_stop_loss():

    data = make_prices([
        {
            "Open": 100,
            "High": 101,
            "Low": 97,
            "Close": 98,
        }
    ])

    result = calculate_managed_exit(
        entry_price=100,
        price_df=data,
        recommendation_date="2024-01-01",
    )

    assert result["managed_exit_reason"] == "initial_sl"

    assert result["managed_exit_price"] == pytest.approx(98)

    assert result["managed_net_return_pct"] == pytest.approx(-2)


def test_open_activation_uses_one_percent_below_open():

    data = make_prices([
        {
            "Open": 103,
            "High": 104,
            "Low": 99,
            "Close": 100,
        }
    ])

    result = calculate_managed_exit(
        entry_price=100,
        price_df=data,
        recommendation_date="2024-01-01",
    )

    assert result["managed_exit_reason"] == "trailing_sl"

    assert result["managed_exit_price"] == pytest.approx(101.97)

    assert result["managed_net_return_pct"] == pytest.approx(1.97)


def test_intraday_activation_applies_from_next_session():

    data = make_prices([
        {
            "Open": 101,
            "High": 103,
            "Low": 100.7,
            "Close": 102,
        },
        {
            "Open": 101,
            "High": 102,
            "Low": 100.4,
            "Close": 101,
        },
        {
            "Open": 101,
            "High": 102,
            "Low": 100.8,
            "Close": 101,
        },
        {
            "Open": 101,
            "High": 102,
            "Low": 100.8,
            "Close": 101,
        },
        {
            "Open": 101,
            "High": 102,
            "Low": 100.8,
            "Close": 101,
        },
    ])

    result = calculate_managed_exit(
        entry_price=100,
        price_df=data,
        recommendation_date="2024-01-01",
    )

    assert result["managed_exit_reason"] == "protected_profit"

    assert result["managed_exit_price"] == pytest.approx(100.5)


def test_trailing_stop_only_moves_upwards():

    data = make_prices([
        {
            "Open": 105,
            "High": 106,
            "Low": 104.5,
            "Close": 105,
        },
        {
            "Open": 104,
            "High": 105,
            "Low": 103.8,
            "Close": 104,
        },
    ])

    result = calculate_managed_exit(
        entry_price=100,
        price_df=data,
        recommendation_date="2024-01-01",
    )

    assert result["managed_exit_reason"] == "trailing_sl"

    assert result["managed_exit_price"] == pytest.approx(103.95)


def test_gap_through_initial_stop_exits_at_open():

    data = make_prices([
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 100,
        },
        {
            "Open": 97,
            "High": 99,
            "Low": 96,
            "Close": 98,
        },
    ])

    result = calculate_managed_exit(
        entry_price=100,
        price_df=data,
        recommendation_date="2024-01-01",
    )

    assert result["managed_exit_reason"] == "initial_sl"

    assert result["managed_exit_price"] == pytest.approx(97)


def test_fifth_session_close_is_time_exit():

    data = make_prices([
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 100,
        },
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 100,
        },
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 100,
        },
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 100,
        },
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 104,
        },
    ])

    result = calculate_managed_exit(
        entry_price=100,
        price_df=data,
        recommendation_date="2024-01-01",
    )

    assert result["managed_exit_reason"] == "time_exit"

    assert result["managed_exit_price"] == pytest.approx(104)

    assert result["managed_net_return_pct"] == pytest.approx(4)


def test_incomplete_history_does_not_create_time_exit():

    data = make_prices([
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 100,
        },
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 100,
        },
    ])

    result = calculate_managed_exit(
        entry_price=100,
        price_df=data,
        recommendation_date="2024-01-01",
    )

    assert all(
        value is None
        for value in result.values()
    )


def test_entry_date_is_excluded():

    data = make_prices([
        {
            "Open": 100,
            "High": 103,
            "Low": 95,
            "Close": 100,
        },
        {
            "Open": 100,
            "High": 101,
            "Low": 99,
            "Close": 100,
        },
    ])

    signal_date = data.iloc[0]["Date"]

    result = calculate_managed_exit(
        entry_price=100,
        price_df=data,
        recommendation_date=signal_date,
    )

    assert all(
        value is None
        for value in result.values()
    )