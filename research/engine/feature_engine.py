# -*- coding: utf-8 -*-
"""
Created on Fri Sep  4 11:52:40 2026

@author: mohak
"""

from __future__ import annotations

import pandas as pd

from indicators.ema_engine import calculate_ema
from indicators.rsi_engine import calculate_rsi_series


def _feature_parameters(feature):
    params=dict(feature.get("parameters") or {})
    if feature.get("period") is not None and "period" not in params:
        params["period"]=feature["period"]
    return params


def calculate_sma_series(
    values: pd.Series,
    period: int
) -> pd.Series:
    if period <= 0:
        raise ValueError("period must be greater than zero.")

    return values.rolling(
        window=period,
        min_periods=period
    ).mean()


def calculate_average_volume(
    volume: pd.Series,
    period: int
) -> pd.Series:
    return calculate_sma_series(volume, period)


def calculate_average_delivery_percentage(
    delivery_percentage: pd.Series,
    period: int,
) -> pd.Series:
    """
    Lagged rolling average, containing only delivery data
    available before the current signal session.
    """

    if period <= 0:
        raise ValueError("period must be greater than zero.")

    values = pd.to_numeric(
        delivery_percentage,
        errors="coerce",
    )

    return (
        values.shift(1)
        .rolling(
            window=period,
            min_periods=period,
        )
        .mean()
    )


def calculate_return_series(
    close_prices: pd.Series,
    period: int
) -> pd.Series:
    if period <= 0:
        raise ValueError("period must be greater than zero.")

    return (
        close_prices
        .pct_change(periods=period)
        * 100
    )


def calculate_relative_volume(
    volume: pd.Series,
    period: int,
) -> pd.Series:
    """
    Current session volume / average volume of prior sessions.

    The current session is excluded from the baseline.
    """

    if period <= 0:
        raise ValueError("period must be greater than zero.")

    numeric_volume = pd.to_numeric(
        volume,
        errors="coerce",
    )

    previous_average = (
        numeric_volume
        .shift(1)
        .rolling(
            window=period,
            min_periods=period,
        )
        .mean()
    )

    return (
        numeric_volume
        .div(previous_average.where(previous_average > 0))
    )


def calculate_delivery_percentage_ratio(
    delivery_percentage: pd.Series,
    period: int = 5,
) -> pd.Series:
    """
    Latest available delivery percentage divided by the
    average of the preceding `period` delivery observations.

    At signal session T:
      numerator   = DELIV_PER[T-1]
      denominator = mean(DELIV_PER[T-6 ... T-2]) for period=5

    The numerator is deliberately excluded from the baseline.
    """

    if period <= 0:
        raise ValueError("period must be greater than zero.")

    values = pd.to_numeric(
        delivery_percentage,
        errors="coerce",
    )

    latest_available = values.shift(1)

    preceding_average = (
        values.shift(2)
        .rolling(
            window=period,
            min_periods=period,
        )
        .mean()
    )

    return latest_available.div(
        preceding_average.where(preceding_average > 0)
    )


def calculate_trend_state(
    close_prices: pd.Series,
    fast_period: int = 10,
    slow_period: int = 30,
) -> pd.Series:
    """
    Causal EMA trend classification.

    Requires a full fast/slow EMA warm-up.
    """

    if fast_period <= 0 or slow_period <= 0:
        raise ValueError("EMA periods must be positive.")

    if fast_period >= slow_period:
        raise ValueError("fast_period must be smaller than slow_period.")

    close = pd.to_numeric(
        close_prices,
        errors="coerce",
    )

    ema_fast = close.ewm(
        span=fast_period,
        adjust=False,
        min_periods=fast_period,
    ).mean()

    ema_slow = close.ewm(
        span=slow_period,
        adjust=False,
        min_periods=slow_period,
    ).mean()

    valid = (
        close.notna()
        & ema_fast.notna()
        & ema_slow.notna()
    )

    trend = pd.Series(
        pd.NA,
        index=close.index,
        dtype="object",
    )

    trend.loc[valid] = "SIDEWAYS"

    trend.loc[
        valid
        & close.gt(ema_fast)
        & ema_fast.gt(ema_slow)
    ] = "UPTREND"

    trend.loc[
        valid
        & close.lt(ema_fast)
        & ema_fast.lt(ema_slow)
    ] = "DOWNTREND"

    return trend


def calculate_features(
    dataframe: pd.DataFrame,
    features: list[dict]
) -> pd.DataFrame:

    required_columns = {
        "SYMBOL",
        "TIMESTAMP",
        "CLOSE",
    }

    missing_columns = required_columns - set(dataframe.columns)

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {sorted(missing_columns)}"
        )

    result = dataframe.copy()

    result["TIMESTAMP"] = pd.to_datetime(result["TIMESTAMP"])

    result = result.sort_values(
        ["SYMBOL", "TIMESTAMP"]
    ).reset_index(drop=True)
    
    result["STOCK_TREND"] = (
        result
        .groupby("SYMBOL", sort=False)["CLOSE"]
        .transform(
            lambda x: calculate_trend_state(
                x,
                fast_period=10,
                slow_period=30,
            )
        )
    )
    # ----------------------------------------------------------
    # PRICE ACTION / CANDLE FEATURES
    # ----------------------------------------------------------

    candle_features = {
        "upper_wick",
        "lower_wick",
        "candle_range",
        "body",
        "upper_wick_pct",
        "lower_wick_pct",
        "body_pct",
        "close_position",
    }

    requested_candle_features = {
        str(feature["type"]).lower()
        for feature in features
    } & candle_features

    if requested_candle_features:
        required_ohlc = {"OPEN", "HIGH", "LOW", "CLOSE"}
        missing_ohlc = required_ohlc - set(result.columns)

        if missing_ohlc:
            raise ValueError(
                f"Candle features require OHLC columns: "
                f"{sorted(missing_ohlc)}"
            )

        for column in required_ohlc:
            result[column] = pd.to_numeric(
                result[column],
                errors="coerce",
            )
            
    if any(
        feature["type"].lower()
        in {
            "upper_wick",
            "lower_wick",
            "candle_range",
            "body",
            "upper_wick_pct",
            "lower_wick_pct",
            "body_pct",
            "close_position",
        }
        for feature in features
    ):

        result["CANDLE_RANGE"] = (
            result["HIGH"] - result["LOW"]
        )

        result["BODY"] = (
            result["CLOSE"] - result["OPEN"]
        ).abs()

        result["UPPER_WICK"] = (
            result["HIGH"]
            - result[["OPEN", "CLOSE"]].max(axis=1)
        )

        result["LOWER_WICK"] = (
            result[["OPEN", "CLOSE"]].min(axis=1)
            - result["LOW"]
        )

        candle_range = result["CANDLE_RANGE"]

        result["UPPER_WICK_PCT"] = (
            result["UPPER_WICK"]
            .div(candle_range.replace(0, pd.NA))
            * 100
        )

        result["LOWER_WICK_PCT"] = (
            result["LOWER_WICK"]
            .div(candle_range.replace(0, pd.NA))
            * 100
        )

        result["BODY_PCT"] = (
            result["BODY"]
            .div(candle_range.replace(0, pd.NA))
            * 100
        )

        result["CLOSE_POSITION"] = (
            (
                result["CLOSE"]
                - result["LOW"]
            )
            .div(candle_range.replace(0, pd.NA))
            * 100
        )
        
    for feature in features:

        feature_type = feature["type"].lower()
        parameters = _feature_parameters(feature)
        period = parameters.get("period")

        if period is not None:
            period = int(period)

        # --------------------------------------------------
        # RAW OHLC PRICE FEATURES
        # --------------------------------------------------

        if feature_type in {"open", "high", "low", "close"}:

            column = feature_type.upper()

            if column not in result.columns:
                raise ValueError(
                    f"{column} column is required "
                    f"for the {feature_type} feature."
                )

            result[column] = pd.to_numeric(
                result[column],
                errors="coerce",
            )

        elif feature_type == "rsi":

            if period is None:
                raise ValueError(
                    "RSI requires a period."
                )

            result[f"RSI_{period}"] = (
                result
                .groupby("SYMBOL")["CLOSE"]
                .transform(
                    lambda x: calculate_rsi_series(
                        x,
                        period
                    )
                )
            )

        elif feature_type == "ema":

            if period is None:
                raise ValueError(
                    "EMA requires a period."
                )

            result[f"EMA_{period}"] = (
                result
                .groupby("SYMBOL")["CLOSE"]
                .transform(
                    lambda x: calculate_ema(
                        x,
                        period
                    )
                )
            )

        elif feature_type == "sma":

            if period is None:
                raise ValueError(
                    "SMA requires a period."
                )

            result[f"SMA_{period}"] = (
                result
                .groupby("SYMBOL")["CLOSE"]
                .transform(
                    lambda x: calculate_sma_series(
                        x,
                        period
                    )
                )
            )

        elif feature_type == "volume":

            result["VOLUME"] = result["TOTTRDQTY"]

        elif feature_type == "average_volume":

            if period is None:
                raise ValueError(
                    "Average Volume requires a period."
                )

            result[f"AVG_VOLUME_{period}"] = (
                result
                .groupby("SYMBOL")["TOTTRDQTY"]
                .transform(
                    lambda x: calculate_average_volume(
                        x,
                        period
                    )
                )
            )

        elif feature_type == "relative_volume":

            if period is None:
                raise ValueError(
                    "Relative Volume requires a period."
                )

            if "TOTTRDQTY" not in result.columns:
                raise ValueError(
                    "TOTTRDQTY column is required "
                    "for relative_volume."
                )

            result[f"RELATIVE_VOLUME_{period}"] = (
                result
                .groupby("SYMBOL")["TOTTRDQTY"]
                .transform(
                    lambda x: calculate_relative_volume(
                        x,
                        period,
                    )
                )
            )
            
        elif feature_type == "delivery_percentage":
        
            if "DELIV_PER" not in result.columns:
                raise ValueError(
                    "DELIV_PER column is required for delivery_percentage."
                )
        
            result["DELIVERY_PERCENTAGE"] = (
                result
                .groupby("SYMBOL")["DELIV_PER"]
                .shift(1)
            )

        elif feature_type == "average_delivery_percentage":

            if period is None:
                raise ValueError(
                    "Average Delivery % requires a period."
                )

            if "DELIV_PER" not in result.columns:
                raise ValueError(
                    "DELIV_PER column is required "
                    "for average_delivery_percentage."
                )

            result[f"AVG_DELIVERY_PERCENTAGE_{period}"] = (
                result
                .groupby("SYMBOL")["DELIV_PER"]
                .transform(
                    lambda x: calculate_average_delivery_percentage(
                        x,
                        period
                    )
                )
            )

        elif feature_type == "delivery_percentage_vs_average":
        
            if period is None:
                raise ValueError(
                    "Delivery percentage comparison requires a period."
                )
        
            if "DELIV_PER" not in result.columns:
                raise ValueError(
                    "DELIV_PER column is required for "
                    "delivery_percentage_vs_average."
                )
        
            result[f"DELIVERY_PERCENTAGE_RATIO_{period}"] = (
                result
                .groupby("SYMBOL")["DELIV_PER"]
                .transform(
                    lambda x: calculate_delivery_percentage_ratio(
                        x,
                        period=period,
                    )
                )
            )
            
        elif feature_type == "return":

            if period is None:
                raise ValueError(
                    "Return requires a period."
                )

            result[f"RETURN_{period}"] = (
                result
                .groupby("SYMBOL")["CLOSE"]
                .transform(
                    lambda x: calculate_return_series(
                        x,
                        period
                    )
                )
            )

        elif feature_type in {
            "upper_wick",
            "lower_wick",
            "candle_range",
            "body",
            "upper_wick_pct",
            "lower_wick_pct",
            "body_pct",
            "close_position",
        }:
            # These columns were calculated in the
            # PRICE ACTION / CANDLE FEATURES section above.
            continue

        else:
            raise ValueError(
                f"Unsupported feature type: {feature_type}"
            )

    return result