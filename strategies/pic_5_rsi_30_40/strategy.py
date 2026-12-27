from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Sun Dec 27 16:11:32 2026

@author: mohak
"""

"""
PIC_5 - RSI_30_40

Forward-testing strategy.

Entry condition:
    Latest processed RSI(14) is between 30 and 40, inclusive.

Entry price:
    Latest same-day yfinance 1-minute candle CLOSE.

Important:
    The one-minute candle close is the exact price returned by
    the yfinance response, not a guaranteed live LTP or executable
    broker price.

The existing Strategy 2 data loader and RSI calculation are reused.
Strategy 2's signal-generation or ranking logic is not modified.
"""


import math
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from config.paths import STRATEGIES_FOLDER
from reports.excel_report_generator import save_output

from strategies.strategy2.accumulation import Strategy2
from strategies.strategy2.strategy2_config import Strategy2Config


STRATEGY_NAME = "PIC_5 - RSI_30_40"

STRATEGY_FOLDER = "pic_5_rsi_30_40"

IST = ZoneInfo("Asia/Kolkata")

RSI_PERIOD = 14

RSI_LOWER_BOUND = 30.0

RSI_UPPER_BOUND = 40.0

YFINANCE_INTERVAL = "1m"

YFINANCE_BATCH_SIZE = 25


OUTPUT_COLUMNS = [
    "recommendation_date",
    "strategy_name",
    "stock_symbol",
    "rsi_14",
    "rsi_signal_date",
    "entry_close_price",
    "entry_price_timestamp",
    "entry_price_retrieved_at",
    "entry_price_source",
]


def _extract_ticker_frame(
    downloaded: pd.DataFrame,
    ticker: str,
) -> pd.DataFrame:
    """
    Extract one ticker from yfinance's possible MultiIndex response.
    """

    if (
        downloaded is None
        or downloaded.empty
    ):
        return pd.DataFrame()

    if not isinstance(
        downloaded.columns,
        pd.MultiIndex,
    ):
        return downloaded.copy()

    for level in range(
        downloaded.columns.nlevels
    ):

        try:
            values = (
                downloaded.columns
                .get_level_values(level)
            )

            if ticker not in values:
                continue

            frame = downloaded.xs(
                ticker,
                axis=1,
                level=level,
                drop_level=True,
            )

            if isinstance(
                frame.columns,
                pd.MultiIndex,
            ):
                frame.columns = (
                    frame.columns
                    .get_level_values(0)
                )

            return frame.copy()

        except (
            KeyError,
            ValueError,
        ):
            continue

    return pd.DataFrame()


def _fetch_current_yfinance_prices(
    symbols: list[str],
    recommendation_date: date,
) -> dict[str, dict]:
    """
    Fetch latest 1-minute CLOSE for each candidate.

    Returns:
        {
            "RELIANCE": {
                "price": float,
                "bar_timestamp": ISO timestamp,
                "retrieved_at": ISO timestamp
            }
        }

    Only same-day bars are accepted. A stale previous-session
    price is never silently used as today's entry.
    """

    quotes: dict[str, dict] = {}

    if not symbols:
        return quotes

    for offset in range(
        0,
        len(symbols),
        YFINANCE_BATCH_SIZE,
    ):

        batch_symbols = symbols[
            offset:
            offset + YFINANCE_BATCH_SIZE
        ]

        ticker_map = {
            symbol: f"{symbol}.NS"
            for symbol in batch_symbols
        }

        batch_tickers = list(
            ticker_map.values()
        )

        try:
            downloaded = yf.download(
                tickers=batch_tickers,
                period="1d",
                interval=YFINANCE_INTERVAL,
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )

        except Exception as exc:

            print(
                "PIC_5 yfinance download failed "
                f"for batch {batch_tickers[:5]}: {exc}"
            )

            continue

        retrieved_at = datetime.now(
            IST
        ).isoformat()

        for symbol, ticker in ticker_map.items():

            frame = _extract_ticker_frame(
                downloaded,
                ticker,
            )

            if (
                frame.empty
                or "Close" not in frame.columns
            ):
                continue

            close_prices = pd.to_numeric(
                frame["Close"],
                errors="coerce",
            ).dropna()

            if close_prices.empty:
                continue

            raw_timestamp = close_prices.index[-1]

            bar_timestamp = pd.Timestamp(
                raw_timestamp
            )

            if bar_timestamp.tzinfo is None:

                bar_timestamp = (
                    bar_timestamp.tz_localize(
                        IST
                    )
                )

            else:

                bar_timestamp = (
                    bar_timestamp.tz_convert(
                        IST
                    )
                )

            # Reject the previous session's last available bar.
            if bar_timestamp.date() != recommendation_date:
                continue

            price = float(
                close_prices.iloc[-1]
            )

            if (
                not math.isfinite(price)
                or price <= 0
            ):
                continue

            quotes[symbol] = {
                "price": price,
                "bar_timestamp": (
                    bar_timestamp.isoformat()
                ),
                "retrieved_at": retrieved_at,
            }

    return quotes


def run_pic_5(
    recommendation_date: date | None = None,
    save_output_flag: bool = True,
) -> dict:
    """
    Run PIC_5 and save its own recommendation CSV.

    The recommendation date is the current date in India.
    The RSI signal date is stored separately because processed
    Bhavcopy data may represent the latest completed NSE session.
    """

    recommendation_date = (
        recommendation_date
        or datetime.now(IST).date()
    )

    # ----------------------------------------------------------
    # 1. LOAD EXISTING PROCESSED BHAVCOPY HISTORY
    # ----------------------------------------------------------

    loader = Strategy2(
        Strategy2Config(
            history_window=60,
            rsi_period=RSI_PERIOD,
        )
    )

    history = loader._load_history(
        recommendation_date
    )

    if history.empty:

        recommendations = pd.DataFrame(
            columns=OUTPUT_COLUMNS
        )

    else:

        # ------------------------------------------------------
        # 2. CALCULATE RSI(14)
        # ------------------------------------------------------

        history = loader._add_rsi(
            history.copy()
        )

        history["TIMESTAMP"] = pd.to_datetime(
            history["TIMESTAMP"],
            errors="coerce",
        )

        history = history.dropna(
            subset=["TIMESTAMP"]
        )

        if history.empty:

            recommendations = pd.DataFrame(
                columns=OUTPUT_COLUMNS
            )

        else:

            # --------------------------------------------------
            # 3. KEEP THE LATEST PROCESSED TRADING SESSION
            # --------------------------------------------------

            latest_signal_date = (
                history["TIMESTAMP"].max()
            )

            latest = history.loc[
                history["TIMESTAMP"]
                == latest_signal_date
            ].copy()

            latest["RSI_14"] = pd.to_numeric(
                latest["RSI_14"],
                errors="coerce",
            )

            # --------------------------------------------------
            # 4. RSI BETWEEN 30 AND 40, INCLUSIVE
            # --------------------------------------------------

            candidates = latest.loc[
                latest["RSI_14"].between(
                    RSI_LOWER_BOUND,
                    RSI_UPPER_BOUND,
                    inclusive="both",
                )
            ].copy()

            symbols = sorted(
                candidates["SYMBOL"]
                .dropna()
                .astype(str)
                .str.strip()
                .str.upper()
                .unique()
                .tolist()
            )

            # --------------------------------------------------
            # 5. FETCH SAME-DAY YFINANCE ENTRY SNAPSHOTS
            # --------------------------------------------------

            quotes = _fetch_current_yfinance_prices(
                symbols=symbols,
                recommendation_date=recommendation_date,
            )

            rows = []

            for _, row in candidates.iterrows():

                symbol = (
                    str(row["SYMBOL"])
                    .strip()
                    .upper()
                )

                quote = quotes.get(symbol)

                # Do not create a recommendation without a
                # valid same-day yfinance entry snapshot.
                if quote is None:
                    continue

                rows.append(
                    {
                        "recommendation_date":
                            recommendation_date.isoformat(),

                        "strategy_name":
                            STRATEGY_NAME,

                        "stock_symbol":
                            symbol,

                        "rsi_14":
                            round(
                                float(row["RSI_14"]),
                                2,
                            ),

                        "rsi_signal_date":
                            latest_signal_date.date().isoformat(),

                        # Preserve the actual returned value.
                        # Do not round this field.
                        "entry_close_price":
                            quote["price"],

                        "entry_price_timestamp":
                            quote["bar_timestamp"],

                        "entry_price_retrieved_at":
                            quote["retrieved_at"],

                        "entry_price_source":
                            "yfinance_1m_close",
                    }
                )

            recommendations = pd.DataFrame(
                rows,
                columns=OUTPUT_COLUMNS,
            )

    # ----------------------------------------------------------
    # 6. SAVE STRATEGY OUTPUT
    # ----------------------------------------------------------

    # Ensure the directory exists so analysis discovery can find it.
    (
        STRATEGIES_FOLDER
        / STRATEGY_FOLDER
    ).mkdir(
        parents=True,
        exist_ok=True,
    )

    if save_output_flag:

        save_output(
            dataframe=recommendations,
            folder_name=(
                f"strategies/{STRATEGY_FOLDER}"
            ),
            file_name=(
                f"{STRATEGY_FOLDER}_"
                f"{recommendation_date.isoformat()}.csv"
            ),
            save_output=True,
        )

    print(
        f"\n{STRATEGY_NAME}: "
        f"{len(recommendations)} recommendations"
    )

    return {
        "strategy_name": STRATEGY_NAME,
        "recommendations": recommendations,
    }