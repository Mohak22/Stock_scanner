# -*- coding: utf-8 -*-
"""
Created on Fri Sep  4 12:03:36 2026

@author: mohak
"""

"""
Research engine for the Stock Scanner Research Cockpit.

Responsibilities:

1. Apply strategy entry conditions.
2. Calculate stock forward returns.
3. Calculate aggregate stock performance.
4. Calculate market-relative performance.
5. Analyze performance by stock.
6. Analyze performance by feature value.
7. Analyze performance by market regime.
8. Build research diagnostics.

Important architecture:

- This engine calculates signals and stock forward returns on the
  COMPLETE extended dataset.
- Training / Validation / Testing splitting is handled by api/main.py.
- Market forward returns and market regime are attached by api/main.py.
- The engine never uses future information to create a signal.
"""

import numpy as np
import pandas as pd

from research.engine.condition_engine import apply_conditions
from research.engine.return_engine import calculate_forward_returns
from research.engine.feature_engine import calculate_features

# ======================================================================
# HELPERS
# ======================================================================

def _safe_float(value):
    """
    Convert a value to a JSON-safe float.
    """

    if value is None:
        return None

    try:
        value = float(value)
    except (TypeError, ValueError):
        return None

    if not np.isfinite(value):
        return None

    return value


def _round(value, digits=4):
    """
    Safely round a numeric value.
    """

    value = _safe_float(value)

    if value is None:
        return None

    return round(value, digits)


# ======================================================================
# PERFORMANCE METRICS
# ======================================================================

def _performance_metrics(
    dataframe: pd.DataFrame,
    return_column: str,
    market_column: str | None = None,
    excess_column: str | None = None,
) -> dict:
    """
    Calculate stock, market and excess-return metrics.
    """

    result = {
        "observations": 0,

        "average_return": None,
        "median_return": None,
        "positive_return_pct": None,
        "negative_return_pct": None,
        "best_return": None,
        "worst_return": None,

        "market_observations": 0,
        "average_market_return": None,
        "median_market_return": None,

        "excess_observations": 0,
        "average_excess_return": None,
        "median_excess_return": None,
        "outperformed_market_pct": None,
    }

    if return_column not in dataframe.columns:
        return result

    stock_returns = pd.to_numeric(
        dataframe[return_column],
        errors="coerce",
    ).dropna()

    result["observations"] = int(
        len(stock_returns)
    )

    if stock_returns.empty:
        return result

    result["average_return"] = _round(
        stock_returns.mean()
    )

    result["median_return"] = _round(
        stock_returns.median()
    )

    result["positive_return_pct"] = _round(
        (stock_returns > 0).mean() * 100,
        2,
    )

    result["negative_return_pct"] = _round(
        (stock_returns < 0).mean() * 100,
        2,
    )

    result["best_return"] = _round(
        stock_returns.max()
    )

    result["worst_return"] = _round(
        stock_returns.min()
    )

    # ----------------------------------------------------------
    # Market
    # ----------------------------------------------------------

    if market_column is not None:

        if market_column in dataframe.columns:

            market_returns = pd.to_numeric(
                dataframe[market_column],
                errors="coerce",
            ).dropna()

            result["market_observations"] = int(
                len(market_returns)
            )

            if not market_returns.empty:

                result["average_market_return"] = _round(
                    market_returns.mean()
                )

                result["median_market_return"] = _round(
                    market_returns.median()
                )

    # ----------------------------------------------------------
    # Excess
    # ----------------------------------------------------------

    if excess_column is not None:

        if excess_column in dataframe.columns:

            excess_returns = pd.to_numeric(
                dataframe[excess_column],
                errors="coerce",
            ).dropna()

            result["excess_observations"] = int(
                len(excess_returns)
            )

            if not excess_returns.empty:

                result["average_excess_return"] = _round(
                    excess_returns.mean()
                )

                result["median_excess_return"] = _round(
                    excess_returns.median()
                )

                result["outperformed_market_pct"] = _round(
                    (excess_returns > 0).mean() * 100,
                    2,
                )

    return result


# ======================================================================
# A3.1 — ANALYSIS BY STOCK
# ======================================================================

def analyze_by_stock(
    signal_data: pd.DataFrame,
    horizons: list[int],
) -> dict:
    """
    Analyze performance separately for every stock.
    """

    if signal_data.empty:
        return {}

    if "SYMBOL" not in signal_data.columns:
        return {}

    result = {}

    for symbol, stock_data in signal_data.groupby(
        "SYMBOL",
        sort=True,
    ):

        stock_result = {
            "signal_count": int(
                len(stock_data)
            ),
            "performance": {},
        }

        for horizon in horizons:

            horizon = int(horizon)

            stock_result["performance"][
                f"T+{horizon}"
            ] = _performance_metrics(
                dataframe=stock_data,
                return_column=f"RETURN_T{horizon}",
                market_column=f"MARKET_RETURN_T{horizon}",
                excess_column=f"EXCESS_RETURN_T{horizon}",
            )

        result[str(symbol)] = stock_result

    return result


# ======================================================================
# A3.2 — FEATURE BUCKETING
# ======================================================================

def _resolve_feature_column(
    signal_data: pd.DataFrame,
    feature: dict,
):
    """Resolve feature columns, including normalized parameters."""

    feature_type = str(
        feature.get("type", "")
    ).strip()

    synthetic_columns = {
        "stock_trend": "STOCK_TREND",
        "market_trend": "MARKET_TREND",
        "market_rsi": "MARKET_RSI_9",
    }

    parameters = dict(
        feature.get("parameters") or {}
    )

    if feature.get("period") is not None:
        parameters.setdefault(
            "period",
            feature["period"],
        )

    period = parameters.get("period")

    candidates = []

    if period is not None:
        try:
            period = int(period)
        except (TypeError, ValueError):
            period = None

    if period is not None:
        candidates.extend([
            f"{feature_type}_{period}",
            f"{feature_type.upper()}_{period}",
        ])

    candidates.extend([
        feature_type,
        feature_type.upper(),
        feature_type.lower(),
    ])

    mapped_column = synthetic_columns.get(
        feature_type.lower()
    )
    
    if mapped_column:
        candidates.insert(0, mapped_column)
    
    lookup = {
        str(column).upper(): column
        for column in signal_data.columns
    }

    for candidate in candidates:
        resolved = lookup.get(str(candidate).upper())

        if resolved is not None:
            return resolved

    return None


def _make_feature_buckets(
    series: pd.Series,
    feature_column: str | None = None,
) -> pd.Series:
    """
    Create fixed research buckets for selected features.

    Unknown numeric features retain quartile bucketing.
    Missing observations remain unclassified.
    """

    column = str(feature_column or "").upper()

    values = pd.to_numeric(
        series,
        errors="coerce",
    )

    buckets = pd.Series(
        pd.NA,
        index=series.index,
        dtype="object",
    )

    valid = values.notna()

    if not valid.any():
        return buckets

    # ======================================================
    # STOCK RSI(9)
    # ======================================================

    if column == "RSI_9":

        conditions = [
            values < 30,
            (values >= 30) & (values < 40),
            (values >= 40) & (values < 50),
            (values >= 50) & (values < 60),
            (values >= 60) & (values <= 70),
            values > 70,
        ]

        labels = [
            "BELOW_30",
            "30_TO_40",
            "40_TO_50",
            "50_TO_60",
            "60_TO_70",
            "ABOVE_70",
        ]

        buckets.loc[valid] = np.select(
            [condition.loc[valid].to_numpy() for condition in conditions],
            labels,
            default="UNCLASSIFIED",
        )

        return buckets

    # ======================================================
    # MARKET RSI(9)
    # ======================================================

    if column == "MARKET_RSI_9":

        conditions = [
            values < 40,
            (values >= 40) & (values <= 60),
            values > 60,
        ]

        labels = [
            "BELOW_40",
            "40_TO_60",
            "ABOVE_60",
        ]

        buckets.loc[valid] = np.select(
            [condition.loc[valid].to_numpy() for condition in conditions],
            labels,
            default="UNCLASSIFIED",
        )

        return buckets

    # ======================================================
    # RELATIVE VOLUME(20)
    # ======================================================

    if column == "RELATIVE_VOLUME_20":

        conditions = [
            values < 0.9,
            (values >= 0.9) & (values < 1.5),
            (values >= 1.5) & (values <= 2.0),
            values > 2.0,
        ]

        labels = [
            "BELOW_0.9",
            "0.9_TO_1.5",
            "1.5_TO_2.0",
            "ABOVE_2.0",
        ]

        buckets.loc[valid] = np.select(
            [condition.loc[valid].to_numpy() for condition in conditions],
            labels,
            default="UNCLASSIFIED",
        )

        return buckets

    # ======================================================
    # DELIVERY PERCENTAGE VS PREVIOUS FIVE-SESSION AVERAGE
    # ======================================================

    if column == "DELIVERY_PERCENTAGE_RATIO_5":

        at_average = np.isclose(
            values,
            1.0,
            rtol=0,
            atol=1e-9,
        )

        buckets.loc[
            valid & (values < 1.0) & ~at_average
        ] = "BELOW_AVERAGE"

        buckets.loc[
            valid & at_average
        ] = "AT_AVERAGE"

        buckets.loc[
            valid & (values > 1.0) & ~at_average
        ] = "ABOVE_AVERAGE"

        return buckets

    # ======================================================
    # CATEGORICAL TREND FEATURES
    # ======================================================

    if column in {
        "STOCK_TREND",
        "MARKET_TREND",
    }:

        text_values = (
            series
            .astype("string")
            .str.upper()
        )

        allowed = {
            "UPTREND",
            "DOWNTREND",
            "SIDEWAYS",
        }

        valid_trends = text_values.isin(allowed)

        buckets.loc[valid_trends] = (
            text_values.loc[valid_trends]
        )

        return buckets

    # ======================================================
    # FALLBACK: QUARTILE BUCKETS
    # ======================================================

    valid_values = values.loc[valid]

    if valid_values.nunique() < 2:

        buckets.loc[valid] = "ALL"

        return buckets

    try:

        qcut_result = pd.qcut(
            valid_values,
            q=4,
            labels=[
                "Q1_LOW",
                "Q2",
                "Q3",
                "Q4_HIGH",
            ],
            duplicates="drop",
        )

        buckets.loc[valid] = qcut_result.astype(str)

    except ValueError:

        buckets.loc[valid] = "ALL"

    return buckets


# ======================================================================
# A3.2 — ANALYSIS BY FEATURE
# ======================================================================

def analyze_by_feature(
    signal_data: pd.DataFrame,
    features: list[dict],
    horizons: list[int],
) -> dict:
    """
    Analyze strategy performance across fixed feature buckets.

    Includes:
    - Requested feature dimensions.
    - Stock EMA10/EMA30 trend.
    - Market EMA10/EMA30 trend.
    - Market RSI(9).
    - Gross and net performance.
    - Sample-quality flags.

    Feature values are evaluated at signal time.
    """

    if signal_data.empty:
        return {}

    features = list(features or [])

    # Standard market/stock context dimensions.
    context_features = [
        {"type": "stock_trend"},
        {"type": "market_trend"},
        {"type": "market_rsi"},
    ]

    existing_types = {
        str(feature.get("type", "")).lower()
        for feature in features
    }

    for context_feature in context_features:
        if context_feature["type"] not in existing_types:
            features.append(context_feature)

    result = {}
    processed_columns = set()

    for feature in features:

        feature_column = _resolve_feature_column(
            signal_data=signal_data,
            feature=feature,
        )

        if feature_column is None:
            continue

        # Prevent duplicate analysis of the same feature column.
        if feature_column in processed_columns:
            continue

        processed_columns.add(feature_column)

        feature_data = signal_data.copy()

        feature_data["_FEATURE_BUCKET"] = _make_feature_buckets(
            feature_data[feature_column],
            feature_column=feature_column,
        )

        feature_data = feature_data[
            feature_data["_FEATURE_BUCKET"].notna()
        ].copy()

        if feature_data.empty:
            continue

        feature_result = {
            "column": feature_column,
            "buckets": {},
        }

        for bucket, bucket_data in feature_data.groupby(
            "_FEATURE_BUCKET",
            sort=True,
        ):

            numeric_values = pd.to_numeric(
                bucket_data[feature_column],
                errors="coerce",
            )

            has_numeric_values = numeric_values.notna().any()

            bucket_result = {
                "signal_count": int(len(bucket_data)),

                "feature_min": (
                    _round(numeric_values.min())
                    if has_numeric_values
                    else None
                ),

                "feature_max": (
                    _round(numeric_values.max())
                    if has_numeric_values
                    else None
                ),

                "sample_quality": (
                    "LOW_SAMPLE"
                    if len(bucket_data) < 30
                    else "ADEQUATE"
                ),

                "minimum_sample_size": 30,

                "performance": {},
                "net_performance": {},
            }

            for horizon in horizons:

                horizon = int(horizon)

                horizon_key = f"T+{horizon}"

                # ------------------------------------------
                # GROSS PERFORMANCE
                # ------------------------------------------

                bucket_result["performance"][
                    horizon_key
                ] = _performance_metrics(
                    dataframe=bucket_data,
                    return_column=f"RETURN_T{horizon}",
                    market_column=f"MARKET_RETURN_T{horizon}",
                    excess_column=f"EXCESS_RETURN_T{horizon}",
                )

                # ------------------------------------------
                # NET PERFORMANCE AFTER TRANSACTION COSTS
                # ------------------------------------------

                net_column = f"NET_RETURN_T{horizon}"

                if net_column in bucket_data.columns:

                    bucket_result["net_performance"][
                        horizon_key
                    ] = _performance_metrics(
                        dataframe=bucket_data,
                        return_column=net_column,
                        market_column=f"MARKET_RETURN_T{horizon}",
                        excess_column=f"NET_EXCESS_RETURN_T{horizon}",
                    )

            feature_result["buckets"][
                str(bucket)
            ] = bucket_result

        result[feature_column] = feature_result

    return result


# ======================================================================
# A3.3 — ANALYSIS BY MARKET REGIME
# ======================================================================

def analyze_by_market_regime(
    signal_data: pd.DataFrame,
    horizons: list[int],
) -> dict:
    """
    Analyze strategy performance separately under:

        BULL
        NEUTRAL
        BEAR

    MARKET_REGIME must already have been attached by the
    causal regime engine.
    """

    if signal_data.empty:
        return {}

    if "MARKET_REGIME" not in signal_data.columns:
        return {}

    result = {}

    for regime in [
        "BULL",
        "NEUTRAL",
        "BEAR",
    ]:

        regime_data = signal_data[
            signal_data["MARKET_REGIME"]
            == regime
        ].copy()

        regime_result = {
            "signal_count": int(
                len(regime_data)
            ),
            "performance": {},
        }

        for horizon in horizons:

            horizon = int(horizon)

            regime_result["performance"][
                f"T+{horizon}"
            ] = _performance_metrics(
                dataframe=regime_data,
                return_column=f"RETURN_T{horizon}",
                market_column=f"MARKET_RETURN_T{horizon}",
                excess_column=f"EXCESS_RETURN_T{horizon}",
            )

        result[regime] = regime_result

    return result


# ======================================================================
# COMPLETE A3 ANALYSIS
# ======================================================================

def build_research_analysis(
    signal_data: pd.DataFrame,
    features: list[dict],
    horizons: list[int],
) -> dict:
    """
    Build all A3 analysis dimensions.
    """

    return {
        "by_stock": analyze_by_stock(
            signal_data=signal_data,
            horizons=horizons,
        ),
        "by_feature": analyze_by_feature(
            signal_data=signal_data,
            features=features,
            horizons=horizons,
        ),
        "by_market_regime": analyze_by_market_regime(
            signal_data=signal_data,
            horizons=horizons,
        ),
    }


# ======================================================================
# DIAGNOSTICS
# ======================================================================

def build_research_diagnostics(
    dataframe: pd.DataFrame,
    signal_data: pd.DataFrame,
    horizons: list[int],
    features: list[dict] | None = None,
) -> dict:
    """
    Build diagnostics and A3 analysis for one research split.
    """

    if dataframe is None:
        raise ValueError(
            "Historical dataframe cannot be None."
        )

    if signal_data is None:
        raise ValueError(
            "Signal dataframe cannot be None."
        )

    total_rows = int(
        len(dataframe)
    )

    signal_count = int(
        len(signal_data)
    )

    signal_rate = (
        signal_count / total_rows * 100
        if total_rows > 0
        else 0.0
    )

    # ----------------------------------------------------------
    # Stock coverage
    # ----------------------------------------------------------

    if (
        not signal_data.empty
        and "SYMBOL" in signal_data.columns
    ):

        stocks_with_signals = int(
            signal_data["SYMBOL"].nunique()
        )

    else:

        stocks_with_signals = 0

    # ----------------------------------------------------------
    # Signal date range
    # ----------------------------------------------------------

    signal_date_range = {
        "start": None,
        "end": None,
    }

    if (
        not signal_data.empty
        and "TIMESTAMP" in signal_data.columns
    ):

        timestamps = pd.to_datetime(
            signal_data["TIMESTAMP"],
            errors="coerce",
        ).dropna()

        if not timestamps.empty:

            signal_date_range = {
                "start": (
                    timestamps.min()
                    .strftime("%Y-%m-%d")
                ),
                "end": (
                    timestamps.max()
                    .strftime("%Y-%m-%d")
                ),
            }

    # ----------------------------------------------------------
    # Sample quality
    # ----------------------------------------------------------

    if signal_count == 0:

        sample_classification = "NONE"

    elif signal_count < 10:

        sample_classification = "VERY_LOW"

    elif signal_count < 30:

        sample_classification = "LOW"

    else:

        sample_classification = "ADEQUATE"

    # ----------------------------------------------------------
    # Stock coverage quality
    # ----------------------------------------------------------

    if stocks_with_signals == 0:

        stock_classification = "NONE"

    elif stocks_with_signals < 3:

        stock_classification = "LOW"

    else:

        stock_classification = "ADEQUATE"

    # ----------------------------------------------------------
    # Performance + outcomes
    # ----------------------------------------------------------

    performance = {}
    outcome_quality = {}
    warnings = []

    for horizon in horizons:

        horizon = int(horizon)

        return_column = (
            f"RETURN_T{horizon}"
        )

        if return_column not in signal_data.columns:

            raise ValueError(
                f"Expected return column "
                f"'{return_column}' was not found."
            )

        stock_returns = pd.to_numeric(
            signal_data[
                return_column
            ],
            errors="coerce",
        ).dropna()

        observations = int(
            len(stock_returns)
        )

        performance[
            f"T+{horizon}"
        ] = _performance_metrics(
            dataframe=signal_data,
            return_column=return_column,
            market_column=(
                f"MARKET_RETURN_T{horizon}"
            ),
            excess_column=(
                f"EXCESS_RETURN_T{horizon}"
            ),
        )

        if observations == 0:

            classification = "NONE"

            warnings.append(
                f"NO_VALID_OUTCOMES_T{horizon}"
            )

        elif observations < 10:

            classification = "LOW"

            warnings.append(
                f"LOW_VALID_OUTCOMES_T{horizon}"
            )

        else:

            classification = "ADEQUATE"

        outcome_quality[
            f"T+{horizon}"
        ] = {
            "valid_observations": observations,
            "classification": classification,
        }

    # ----------------------------------------------------------
    # General warnings
    # ----------------------------------------------------------

    if signal_count == 0:

        warnings.append(
            "NO_SIGNALS"
        )

    elif signal_count < 10:

        warnings.append(
            "VERY_LOW_SIGNAL_COUNT"
        )

    elif signal_count < 30:

        warnings.append(
            "LOW_SIGNAL_COUNT"
        )

    if stocks_with_signals == 0:

        warnings.append(
            "NO_STOCK_COVERAGE"
        )

    elif stocks_with_signals < 3:

        warnings.append(
            "LOW_STOCK_COVERAGE"
        )


    # ----------------------------------------------------------
    # Survivorship sensitivity: exclude top 10% of symbols
    # ----------------------------------------------------------
    # This is a descriptive concentration stress test, NOT a
    # correction for survivorship bias.
    #
    # For each horizon:
    # 1. Calculate each symbol's mean realized forward return.
    # 2. Rank symbols by that mean return.
    # 3. Exclude the top ceil(10%) of symbols.
    # 4. Recalculate aggregate returns on the remaining signals.
    #
    # Important limitation:
    # The ranking uses realized outcomes from the same sample.
    # Therefore, this is not an unbiased performance estimate,
    # and the excluded symbols must not be treated as a trading rule.

    survivorship_sensitivity = {
        "method": (
            "For each horizon, rank symbols with valid signal "
            "outcomes by mean realized forward return; exclude "
            "the top ceil(10%) of symbols and recompute metrics."
        ),
        "interpretation": (
            "Descriptive concentration stress test only. "
            "The ranking uses realized evaluation outcomes, "
            "so this is not an unbiased performance estimate "
            "and must not be used as a tradable rule."
        ),
        "top_fraction": 0.10,
        "by_horizon": {},
    }

    if (
        not signal_data.empty
        and "SYMBOL" in signal_data.columns
    ):
        for horizon in horizons:
            horizon = int(horizon)
            return_column = f"RETURN_T{horizon}"

            if return_column not in signal_data.columns:
                continue

            valid = signal_data[
                ["SYMBOL", return_column]
            ].copy()

            valid[return_column] = pd.to_numeric(
                valid[return_column],
                errors="coerce",
            )

            valid = valid.dropna(
                subset=["SYMBOL", return_column]
            )

            # Deterministic ranking for reproducibility.
            symbol_means = (
                valid.groupby("SYMBOL")[return_column]
                .mean()
                .sort_values(
                    ascending=False,
                    kind="mergesort",
                )
            )

            symbol_count = int(len(symbol_means))

            excluded_count = (
                int(np.ceil(symbol_count * 0.10))
                if symbol_count >= 2
                else 0
            )

            excluded_symbols = (
                symbol_means.index[:excluded_count].tolist()
                if excluded_count > 0
                else []
            )

            remaining = signal_data[
                ~signal_data["SYMBOL"].isin(excluded_symbols)
            ].copy()

            full_metrics = _performance_metrics(
                dataframe=signal_data,
                return_column=return_column,
            )

            remaining_metrics = _performance_metrics(
                dataframe=remaining,
                return_column=return_column,
            )

            survivorship_sensitivity["by_horizon"][
                f"T+{horizon}"
            ] = {
                "symbols_with_valid_outcomes": symbol_count,
                "excluded_top_symbols_count": excluded_count,
                "excluded_top_symbols": excluded_symbols,
                "remaining_symbols_with_signals": (
                    int(remaining["SYMBOL"].nunique())
                    if not remaining.empty
                    else 0
                ),
                "all_symbols_average_return": (
                    full_metrics["average_return"]
                ),
                "remaining_average_return": (
                    remaining_metrics["average_return"]
                ),
                "remaining_median_return": (
                    remaining_metrics["median_return"]
                ),
                "remaining_observations": (
                    remaining_metrics["observations"]
                ),
            }

    # ----------------------------------------------------------
    # A3 analysis
    # ----------------------------------------------------------

    if features is None:
        features = []

    analysis = build_research_analysis(
        signal_data=signal_data,
        features=features,
        horizons=horizons,
    )

    # ----------------------------------------------------------
    # Return
    # ----------------------------------------------------------

    return {
        "summary": {
            "total_rows": total_rows,
            "signal_count": signal_count,
            "signal_rate": _round(
                signal_rate,
                2,
            ),
            "stocks_with_signals": (
                stocks_with_signals
            ),
            "signal_date_range": (
                signal_date_range
            ),
        },

        "performance": performance,

        "diagnostics": {
            "sample_quality": {
                "signal_count": signal_count,
                "classification": (
                    sample_classification
                ),
            },

            "stock_coverage": {
                "stocks_with_signals": (
                    stocks_with_signals
                ),
                "classification": (
                    stock_classification
                ),
            },

            "outcome_quality": outcome_quality,
        },

        "survivorship_sensitivity": survivorship_sensitivity,

        "analysis": analysis,

        "warnings": sorted(
            set(warnings)
        ),
    }


# ======================================================================
# MAIN RESEARCH EXECUTION
# ======================================================================

def run_research(
    dataframe: pd.DataFrame,
    features: list[dict],
    conditions: list[dict],
    horizons: list[int],
) -> dict:
    """
    Execute research on the COMPLETE extended dataset.

    This function intentionally does NOT split the data into
    Training / Validation / Testing.

    api/main.py performs the split AFTER this function has
    calculated signals and forward returns across the full
    dataset.
    """

    if dataframe is None:

        raise ValueError(
            "Historical dataframe cannot be None."
        )

    if dataframe.empty:

        raise ValueError(
            "Historical dataframe is empty."
        )

    required_columns = {
        "SYMBOL",
        "TIMESTAMP",
    }

    missing_columns = (
        required_columns
        - set(dataframe.columns)
    )

    if missing_columns:

        raise ValueError(
            "Historical dataframe is missing "
            f"required columns: "
            f"{sorted(missing_columns)}"
        )

    # ----------------------------------------------------------
    # Normalize
    # ----------------------------------------------------------

    data = dataframe.copy()

    data["TIMESTAMP"] = pd.to_datetime(
        data["TIMESTAMP"],
        errors="coerce",
    )

    data = data.dropna(
        subset=[
            "SYMBOL",
            "TIMESTAMP",
        ]
    ).copy()

    data["SYMBOL"] = (
        data["SYMBOL"]
        .astype(str)
        .str.strip()
        .str.upper()
    )

    data = (
        data
        .sort_values(
            [
                "SYMBOL",
                "TIMESTAMP",
            ]
        )
        .reset_index(drop=True)
    )

    # ----------------------------------------------------------
    # Calculate requested research features
    # ----------------------------------------------------------

    data = calculate_features(
        dataframe=data,
        features=features,
    )

    # ----------------------------------------------------------
    # Apply conditions
    # ----------------------------------------------------------

    signal_mask = apply_conditions(
        dataframe=data,
        conditions=conditions,
    )

    if not isinstance(
        signal_mask,
        pd.Series,
    ):

        signal_mask = pd.Series(
            signal_mask,
            index=data.index,
        )

    signal_mask = (
        signal_mask
        .fillna(False)
        .astype(bool)
    )

    # ----------------------------------------------------------
    # Forward returns MUST be calculated on the complete
    # dataset before selecting signals.
    # ----------------------------------------------------------

    data_with_returns = (
        calculate_forward_returns(
            dataframe=data,
            horizons=horizons,
        )
    )

    # ----------------------------------------------------------
    # Select signal rows
    # ----------------------------------------------------------

    signal_data = (
        data_with_returns.loc[
            signal_mask
        ].copy()
    )

    signal_data = (
        signal_data
        .sort_values(
            [
                "SYMBOL",
                "TIMESTAMP",
            ]
        )
        .reset_index(drop=True)
    )

    # ----------------------------------------------------------
    # Base performance
    #
    # Market-relative fields are attached later by main.py.
    # ----------------------------------------------------------

    performance = {}

    for horizon in horizons:

        horizon = int(horizon)

        performance[
            f"T+{horizon}"
        ] = _performance_metrics(
            dataframe=signal_data,
            return_column=f"RETURN_T{horizon}",
        )

    # ----------------------------------------------------------
    # Diagnostics
    #
    # At this stage market-relative analysis is empty because
    # main.py attaches market data after this function returns.
    # ----------------------------------------------------------

    diagnostics = build_research_diagnostics(
        dataframe=data_with_returns,
        signal_data=signal_data,
        horizons=horizons,
        features=features,
    )

    return {
        "summary": diagnostics["summary"],
        "performance": performance,
        "diagnostics": diagnostics["diagnostics"],
        "analysis": diagnostics["analysis"],
        "warnings": diagnostics["warnings"],
        "signals": signal_data,
    }