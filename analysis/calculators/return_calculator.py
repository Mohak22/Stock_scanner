# -*- coding: utf-8 -*-
"""
Created on Sun Jun 14 12:28:48 2026

@author: mohak
"""

from datetime import date, timedelta

import pandas as pd
import yfinance as yf

from analysis.calculators.managed_exit_calculator import (
    calculate_managed_exit,
)


def calculate_returns(
    recommendations_df: pd.DataFrame,
    historical_prices: dict[str, pd.DataFrame] | None = None,
    nifty_prices: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """
    Calculate recommendation performance.

    Horizons
    --------
    BTST:
        Next trading session HIGH.

    7D:
        Seven calendar days after recommendation.
        Uses the latest trading session on or before the target
        date, provided the data has reached the target date.

    Managed exit:
        Five subsequent trading sessions maximum.
        Uses the common daily-OHLC managed-exit evaluator.

    No 14-day evaluation is performed.
    """

    if (
        recommendations_df is None
        or recommendations_df.empty
    ):
        return pd.DataFrame()

    analysis_rows = []

    # ----------------------------------------------------------
    # Prepare supplied NIFTY data once, if present.
    # ----------------------------------------------------------

    prepared_nifty_prices = None

    if nifty_prices is not None:

        prepared_nifty_prices = (
            _prepare_price_dataframe(
                nifty_prices
            )
        )

    # ----------------------------------------------------------
    # Process recommendations.
    # ----------------------------------------------------------

    for _, row in recommendations_df.iterrows():

        symbol = _get_value(
            row=row,
            primary_column="stock_symbol",
            fallback_column="SYMBOL",
        )

        entry_price = float(
            _get_value(
                row=row,
                primary_column="entry_close_price",
                fallback_column="CLOSE",
            )
        )

        if (
            pd.isna(entry_price)
            or entry_price <= 0
        ):
            continue

        recommendation_date = pd.Timestamp(
            _get_value(
                row=row,
                primary_column="recommendation_date",
                fallback_column="TIMESTAMP",
            )
        ).normalize()

        target_7d = (
            recommendation_date
            + pd.Timedelta(days=7)
        )

        # ------------------------------------------------------
        # STOCK PRICE DATA
        # ------------------------------------------------------

        if historical_prices is None:

            ticker = f"{symbol}.NS"

            try:
                raw_price_df = yf.download(
                    tickers=ticker,
                    start=recommendation_date.date(),
                    end=(
                        target_7d.date()
                        + timedelta(days=1)
                    ),
                    progress=False,
                    auto_adjust=False,
                )

            except Exception as exc:

                print(
                    f"Stock price download failed for "
                    f"{symbol}: {exc}"
                )

                continue

            price_df = _prepare_price_dataframe(
                raw_price_df
            )

        else:

            if symbol not in historical_prices:
                continue

            price_df = _prepare_price_dataframe(
                historical_prices[symbol]
            )

            price_df = _filter_price_period(
                price_df=price_df,
                start_date=recommendation_date,
                end_date=target_7d,
            )

        if price_df.empty:
            continue

        # ------------------------------------------------------
        # NIFTY PRICE DATA
        # ------------------------------------------------------

        if prepared_nifty_prices is None:

            try:
                raw_nifty_df = yf.download(
                    tickers="^NSEI",
                    start=recommendation_date.date(),
                    end=(
                        target_7d.date()
                        + timedelta(days=1)
                    ),
                    progress=False,
                    auto_adjust=False,
                )

                nifty_df = _prepare_price_dataframe(
                    raw_nifty_df
                )

            except Exception as exc:

                print(
                    f"NIFTY price download failed: {exc}"
                )

                nifty_df = pd.DataFrame()

        else:

            nifty_df = _filter_price_period(
                price_df=prepared_nifty_prices,
                start_date=recommendation_date,
                end_date=target_7d,
            )

        # ------------------------------------------------------
        # NIFTY ENTRY PRICE
        # ------------------------------------------------------

        nifty_entry_price = _get_optional_value(
            row=row,
            column="nifty_50_price",
        )

        if (
            nifty_entry_price is None
            or pd.isna(nifty_entry_price)
        ):

            nifty_entry_row = (
                _get_price_on_or_before(
                    price_df=nifty_df,
                    target_date=recommendation_date,
                )
                if not nifty_df.empty
                else None
            )

            if nifty_entry_row is not None:
                nifty_entry_price = float(
                    nifty_entry_row["Close"]
                )

        else:
            nifty_entry_price = float(
                nifty_entry_price
            )

        # ------------------------------------------------------
        # BTST
        # ------------------------------------------------------

        next_stock_session = (
            _get_next_trading_session(
                price_df=price_df,
                recommendation_date=recommendation_date,
            )
        )

        next_nifty_session = (
            _get_next_trading_session(
                price_df=nifty_df,
                recommendation_date=recommendation_date,
            )
            if not nifty_df.empty
            else None
        )

        btst_return = None
        btst_outperformance = None

        if next_stock_session is not None:

            btst_high = float(
                next_stock_session["High"]
            )

            btst_return = (
                (
                    btst_high - entry_price
                )
                / entry_price
            ) * 100

            if (
                next_nifty_session is not None
                and nifty_entry_price is not None
                and not pd.isna(nifty_entry_price)
                and nifty_entry_price > 0
            ):

                nifty_btst_high = float(
                    next_nifty_session["High"]
                )

                nifty_btst_return = (
                    (
                        nifty_btst_high
                        - nifty_entry_price
                    )
                    / nifty_entry_price
                ) * 100

                btst_outperformance = (
                    btst_return
                    - nifty_btst_return
                )

        # ------------------------------------------------------
        # 7 CALENDAR DAY RETURN
        # ------------------------------------------------------

        # The data must have reached the target date.
        # This prevents a partial week from being presented
        # as a completed seven-day result.

        stock_history_complete = (
            not price_df.empty
            and price_df["Date"].max() >= target_7d
        )

        nifty_history_complete = (
            not nifty_df.empty
            and nifty_df["Date"].max() >= target_7d
        )

        return_7d = None
        outperformance_7d = None

        if stock_history_complete:

            stock_7d_row = (
                _get_price_on_or_before(
                    price_df=price_df,
                    target_date=target_7d,
                )
            )

            if stock_7d_row is not None:

                stock_7d_close = float(
                    stock_7d_row["Close"]
                )

                return_7d = (
                    (
                        stock_7d_close
                        - entry_price
                    )
                    / entry_price
                ) * 100

                if (
                    nifty_history_complete
                    and nifty_entry_price is not None
                    and not pd.isna(nifty_entry_price)
                    and nifty_entry_price > 0
                ):

                    nifty_7d_row = (
                        _get_price_on_or_before(
                            price_df=nifty_df,
                            target_date=target_7d,
                        )
                    )

                    if nifty_7d_row is not None:

                        nifty_7d_close = float(
                            nifty_7d_row["Close"]
                        )

                        nifty_7d_return = (
                            (
                                nifty_7d_close
                                - nifty_entry_price
                            )
                            / nifty_entry_price
                        ) * 100

                        outperformance_7d = (
                            return_7d
                            - nifty_7d_return
                        )

        # ------------------------------------------------------
        # HIGHEST / LOWEST RETURN OVER SEVEN CALENDAR DAYS
        # ------------------------------------------------------

        highest_return = None
        lowest_return = None

        if stock_history_complete:

            # Exclude the recommendation date because the
            # recorded entry may have occurred after some of
            # that date's HIGH/LOW movement.

            evaluation_period = price_df.loc[
                (
                    price_df["Date"]
                    > recommendation_date
                )
                & (
                    price_df["Date"]
                    <= target_7d
                )
            ]

            if not evaluation_period.empty:

                highest_high = float(
                    evaluation_period["High"].max()
                )

                lowest_low = float(
                    evaluation_period["Low"].min()
                )

                highest_return = (
                    (
                        highest_high
                        - entry_price
                    )
                    / entry_price
                ) * 100

                lowest_return = (
                    (
                        lowest_low
                        - entry_price
                    )
                    / entry_price
                ) * 100

        # ------------------------------------------------------
        # MANAGED EXIT
        # ------------------------------------------------------

        managed_exit = calculate_managed_exit(
            entry_price=entry_price,
            price_df=price_df,
            recommendation_date=recommendation_date,
            max_holding_sessions=5,
        )

        # ------------------------------------------------------
        # OUTPUT
        # ------------------------------------------------------

        analysis_row = row.to_dict()

        analysis_row.update(
            {
                "recommendation_date":
                    recommendation_date,

                "analysis_date":
                    date.today(),

                "btst_return_pct":
                    _round_or_none(btst_return),

                "btst_outperformance_pct":
                    _round_or_none(btst_outperformance),

                "return_7d_pct":
                    _round_or_none(return_7d),

                "outperformance_7d_pct":
                    _round_or_none(outperformance_7d),

                "highest_return_pct":
                    _round_or_none(highest_return),

                "lowest_return_pct":
                    _round_or_none(lowest_return),
            }
        )

        analysis_row.update(
            managed_exit
        )

        analysis_rows.append(
            analysis_row
        )

    return pd.DataFrame(
        analysis_rows
    )


# ==============================================================
# PRICE DATA PREPARATION
# ==============================================================

def _prepare_price_dataframe(
    price_df: pd.DataFrame,
) -> pd.DataFrame:

    if (
        price_df is None
        or price_df.empty
    ):
        return pd.DataFrame()

    price_df = price_df.copy()

    # ----------------------------------------------------------
    # Flatten yfinance MultiIndex columns.
    # ----------------------------------------------------------

    if isinstance(
        price_df.columns,
        pd.MultiIndex,
    ):

        known_price_fields = {
            "OPEN",
            "HIGH",
            "LOW",
            "CLOSE",
            "ADJ CLOSE",
            "VOLUME",
        }

        selected_level = None

        for level in range(
            price_df.columns.nlevels
        ):

            values = {
                str(value).upper()
                for value in (
                    price_df.columns
                    .get_level_values(level)
                )
            }

            if (
                values
                & known_price_fields
            ):
                selected_level = level
                break

        if selected_level is None:
            selected_level = 0

        price_df.columns = (
            price_df.columns
            .get_level_values(selected_level)
        )

    # ----------------------------------------------------------
    # Create Date column from index if needed.
    # ----------------------------------------------------------

    if "Date" not in price_df.columns:

        datetime_column = None

        for candidate in (
            "Datetime",
            "Date",
            "TIMESTAMP",
        ):

            if candidate in price_df.columns:
                datetime_column = candidate
                break

        if datetime_column is not None:

            price_df["Date"] = (
                price_df[datetime_column]
            )

        else:

            price_df = (
                price_df.reset_index()
            )

            if "Date" not in price_df.columns:

                possible_date_columns = [
                    column
                    for column in price_df.columns
                    if str(column).lower()
                    in {
                        "datetime",
                        "date",
                        "index",
                    }
                ]

                if not possible_date_columns:
                    return pd.DataFrame()

                price_df = price_df.rename(
                    columns={
                        possible_date_columns[0]: "Date"
                    }
                )

    # ----------------------------------------------------------
    # Normalize date.
    # ----------------------------------------------------------

    price_df["Date"] = pd.to_datetime(
        price_df["Date"],
        errors="coerce",
    )

    price_df = price_df.dropna(
        subset=["Date"]
    )

    price_df["Date"] = (
        price_df["Date"]
        .dt.tz_localize(None)
        .dt.normalize()
        if price_df["Date"].dt.tz is not None
        else price_df["Date"].dt.normalize()
    )

    # ----------------------------------------------------------
    # Normalize OHLC column names.
    # ----------------------------------------------------------

    rename_columns = {}

    for column in price_df.columns:

        upper_column = str(
            column
        ).upper()

        if upper_column == "OPEN":
            rename_columns[column] = "Open"

        elif upper_column == "HIGH":
            rename_columns[column] = "High"

        elif upper_column == "LOW":
            rename_columns[column] = "Low"

        elif upper_column == "CLOSE":
            rename_columns[column] = "Close"

    price_df = price_df.rename(
        columns=rename_columns
    )

    required_columns = [
        "Date",
        "High",
        "Low",
        "Close",
    ]

    if any(
        column not in price_df.columns
        for column in required_columns
    ):
        return pd.DataFrame()

    for column in (
        "Open",
        "High",
        "Low",
        "Close",
    ):

        if column in price_df.columns:

            price_df[column] = pd.to_numeric(
                price_df[column],
                errors="coerce",
            )

    return (
        price_df
        .sort_values("Date")
        .drop_duplicates(
            subset=["Date"],
            keep="last",
        )
        .reset_index(drop=True)
    )


# ==============================================================
# FILTER PRICE PERIOD
# ==============================================================

def _filter_price_period(
    price_df: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
) -> pd.DataFrame:

    if price_df.empty:
        return pd.DataFrame()

    filtered_df = price_df.loc[
        (
            price_df["Date"]
            >= start_date
        )
        & (
            price_df["Date"]
            <= end_date
        )
    ].copy()

    return (
        filtered_df
        .sort_values("Date")
        .reset_index(drop=True)
    )


# ==============================================================
# NEXT TRADING SESSION
# ==============================================================

def _get_next_trading_session(
    price_df: pd.DataFrame,
    recommendation_date: pd.Timestamp,
):

    if price_df is None or price_df.empty:
        return None

    future_sessions = price_df.loc[
        price_df["Date"]
        > recommendation_date
    ]

    if future_sessions.empty:
        return None

    return future_sessions.iloc[0]


# ==============================================================
# PRICE ON OR BEFORE TARGET DATE
# ==============================================================

def _get_price_on_or_before(
    price_df: pd.DataFrame,
    target_date: pd.Timestamp,
):

    if price_df is None or price_df.empty:
        return None

    eligible_prices = price_df.loc[
        price_df["Date"]
        <= target_date
    ]

    if eligible_prices.empty:
        return None

    return eligible_prices.iloc[-1]


# ==============================================================
# SAFE ROUNDING
# ==============================================================

def _round_or_none(
    value,
):

    if value is None or pd.isna(value):
        return None

    return round(
        float(value),
        2,
    )


# ==============================================================
# REQUIRED VALUE
# ==============================================================

def _get_value(
    row: pd.Series,
    primary_column: str,
    fallback_column: str,
):

    if primary_column in row.index:

        value = row[primary_column]

        if not pd.isna(value):
            return value

    if fallback_column in row.index:

        value = row[fallback_column]

        if not pd.isna(value):
            return value

    raise KeyError(
        f"Neither '{primary_column}' nor "
        f"'{fallback_column}' contains a valid value."
    )


# ==============================================================
# OPTIONAL VALUE
# ==============================================================

def _get_optional_value(
    row: pd.Series,
    column: str,
):

    if column not in row.index:
        return None

    return row[column]