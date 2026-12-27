from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Sun Dec 27 16:11:32 2026

@author: mohak
"""

"""
PIC_5 - Return > 5% + RSI(9) between 30 and 40.

This strategy reuses the Research Engine's:
    - Bhavcopy data repository
    - RSI and return feature calculations
    - Signal condition evaluation

Research hypothesis:
    RETURN_1 > 5
    RSI_9 >= 30
    RSI_9 <= 40

Universe:
    Current Nifty 500 snapshot.

Signal price:
    NSE daily Bhavcopy CLOSE.

Entry price:
    Optional same-day yfinance 1-minute CLOSE snapshot.
    This is recorded separately from the research signal price.
"""

import math
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from api.data.github_data import ResearchDataRepository
from config.paths import STRATEGIES_FOLDER
from research.engine.feature_engine import calculate_features
from research.engine.temporal_evaluation import generate_signal_mask


# ============================================================
# CONFIGURATION
# ============================================================

STRATEGY_NAME = "PIC_5 - RSI_30_40"

STRATEGY_FOLDER = "pic_5_rsi_30_40"

IST = ZoneInfo("Asia/Kolkata")

# Research universe used by the saved experiment.
UNIVERSE_TYPE = "major_stocks"

UNIVERSE_MEMBERSHIP_BASIS = "current_snapshot"

UNIVERSE_FILE = "raw/nifty_500_universe.csv"

# Entry conditions.
RETURN_PERIOD = 1

RETURN_THRESHOLD = 5.0

RSI_PERIOD = 9

RSI_LOWER_BOUND = 30.0

RSI_UPPER_BOUND = 40.0

# Match the Research Engine's 120-calendar-day minimum
# historical feature warm-up period.
FEATURE_LOOKBACK_CALENDAR_DAYS = 120

# Optional entry-price snapshot.
YFINANCE_INTERVAL = "1m"

YFINANCE_BATCH_SIZE = 25


FEATURES = [
    {
        "type": "return",
        "parameters": {
            "period": RETURN_PERIOD,
        },
    },
    {
        "type": "rsi",
        "parameters": {
            "period": RSI_PERIOD,
        },
    },
]


ENTRY_CONDITIONS = [
    {
        "left": {
            "feature": "return",
            "parameters": {
                "period": RETURN_PERIOD,
            },
        },
        "operator": ">",
        "right": {
            "value": RETURN_THRESHOLD,
        },
    },
    {
        "left": {
            "feature": "rsi",
            "parameters": {
                "period": RSI_PERIOD,
            },
        },
        "operator": ">=",
        "right": {
            "value": RSI_LOWER_BOUND,
        },
    },
    {
        "left": {
            "feature": "rsi",
            "parameters": {
                "period": RSI_PERIOD,
            },
        },
        "operator": "<=",
        "right": {
            "value": RSI_UPPER_BOUND,
        },
    },
]


OUTPUT_COLUMNS = [
    "recommendation_date",
    "strategy_name",
    "stock_symbol",
    "return_1_pct",
    "rsi_9",
    "rsi_signal_date",
    "signal_close_price",
    "entry_close_price",
    "entry_price_timestamp",
    "entry_price_retrieved_at",
    "entry_price_source",
    "universe_type",
    "universe_membership_basis",
    "data_revision",
]


# ============================================================
# YFINANCE PRICE SNAPSHOT
# ============================================================

def _extract_ticker_frame(
    downloaded: pd.DataFrame,
    ticker: str,
) -> pd.DataFrame:
    """
    Extract one ticker from yfinance's possible MultiIndex response.
    """

    if downloaded is None or downloaded.empty:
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
                downloaded.columns.get_level_values(level)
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
                    frame.columns.get_level_values(0)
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
    Fetch optional same-day one-minute CLOSE snapshots.

    A missing quote does not remove a qualified research signal.

    Returned price is an informational market-data snapshot,
    not a guaranteed executable broker price.
    """

    quotes = {}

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

        try:

            downloaded = yf.download(
                tickers=list(ticker_map.values()),
                period="1d",
                interval=YFINANCE_INTERVAL,
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )

        except Exception as exc:

            print(
                "PIC_5 yfinance snapshot failed "
                f"for batch {list(ticker_map.values())[:5]}: {exc}"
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

            closes = pd.to_numeric(
                frame["Close"],
                errors="coerce",
            ).dropna()

            if closes.empty:
                continue

            timestamp = pd.Timestamp(
                closes.index[-1]
            )

            if timestamp.tzinfo is None:

                timestamp = timestamp.tz_localize(
                    IST
                )

            else:

                timestamp = timestamp.tz_convert(
                    IST
                )

            # Reject stale previous-session quotes.
            if timestamp.date() != recommendation_date:
                continue

            price = float(
                closes.iloc[-1]
            )

            if (
                not math.isfinite(price)
                or price <= 0
            ):
                continue

            quotes[symbol] = {
                "price": price,
                "bar_timestamp": timestamp.isoformat(),
                "retrieved_at": retrieved_at,
            }

    return quotes


# ============================================================
# BHAVCOPY NORMALIZATION
# ============================================================

def _normalise_bhavcopy(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """
    Validate and normalize Bhavcopy data.

    Sorting follows the Research Executor's convention.
    """

    required_columns = {
        "SYMBOL",
        "TIMESTAMP",
        "CLOSE",
    }

    missing_columns = (
        required_columns - set(dataframe.columns)
    )

    if missing_columns:
        raise ValueError(
            "Bhavcopy data is missing required columns: "
            f"{sorted(missing_columns)}"
        )

    result = dataframe.copy()

    result["SYMBOL"] = (
        result["SYMBOL"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )

    result["TIMESTAMP"] = pd.to_datetime(
        result["TIMESTAMP"],
        errors="coerce",
    ).dt.normalize()

    result["CLOSE"] = pd.to_numeric(
        result["CLOSE"],
        errors="coerce",
    )

    result = result.dropna(
        subset=[
            "SYMBOL",
            "TIMESTAMP",
            "CLOSE",
        ]
    )

    result = result[
        result["SYMBOL"].ne("")
        & result["CLOSE"].gt(0)
    ].copy()

    return (
        result
        .sort_values(
            [
                "SYMBOL",
                "TIMESTAMP",
            ]
        )
        .reset_index(drop=True)
    )


# ============================================================
# APPLY NIFTY 500 UNIVERSE
# ============================================================

def _apply_nifty_500_snapshot(
    history: pd.DataFrame,
    repository: ResearchDataRepository,
    data_revision: str,
) -> pd.DataFrame:
    """
    Apply the Nifty 500 universe snapshot.

    The universe CSV and Bhavcopy history are loaded at the
    same Git revision for reproducibility.
    """

    universe = repository.load_csv(
        UNIVERSE_FILE,
        ref=data_revision,
    )

    if "SYMBOL" not in universe.columns:
        raise ValueError(
            "Nifty 500 universe file must contain SYMBOL: "
            f"{UNIVERSE_FILE}"
        )

    members = set(
        universe["SYMBOL"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )

    members.discard("")

    if not members:
        raise ValueError(
            "The Nifty 500 universe snapshot is empty."
        )

    filtered = history.loc[
        history["SYMBOL"].isin(members)
    ].copy()

    if filtered.empty:
        raise ValueError(
            "No Bhavcopy rows remain after applying "
            "the Nifty 500 snapshot."
        )

    return (
        filtered
        .reset_index(drop=True)
    )


# ============================================================
# LOAD LATEST RESEARCH HISTORY
# ============================================================

def _load_latest_research_history(
    recommendation_date: date,
    repository: ResearchDataRepository,
) -> tuple[pd.DataFrame, date, str, date]:
    """
    Load Bhavcopy history using the Research Data Repository.

    The latest completed Bhavcopy session becomes the signal date.
    """

    # Pin all data reads to one Git revision.
    data_revision = repository.get_revision()

    available_dates = repository.list_bhavcopy_dates(
        ref=data_revision
    )

    eligible_dates = []

    for value in available_dates:

        session_date = pd.Timestamp(
            value
        ).date()

        if session_date <= recommendation_date:
            eligible_dates.append(session_date)

    if not eligible_dates:
        raise ValueError(
            "No archived Bhavcopy session is available "
            "on or before "
            f"{recommendation_date.isoformat()}."
        )

    signal_date = max(
        eligible_dates
    )

    history_start = (
        signal_date
        - timedelta(
            days=FEATURE_LOOKBACK_CALENDAR_DAYS
        )
    )

    history = repository.load_bhavcopy(
        history_start,
        signal_date,
        ref=data_revision,
    )

    if (
        history is None
        or history.empty
    ):
        raise ValueError(
            "No Bhavcopy history was returned "
            "for the RSI warm-up window."
        )

    history = _normalise_bhavcopy(
        history
    )

    if history.empty:
        raise ValueError(
            "Bhavcopy history contains no valid rows."
        )

    observed_latest_date = (
        history["TIMESTAMP"].max().date()
    )

    if observed_latest_date != signal_date:
        raise ValueError(
            "Latest Bhavcopy file date and loaded data date "
            "disagree: "
            f"expected {signal_date}, "
            f"received {observed_latest_date}."
        )

    history = _apply_nifty_500_snapshot(
        history=history,
        repository=repository,
        data_revision=data_revision,
    )

    return (
        history,
        signal_date,
        data_revision,
        history_start,
    )


# ============================================================
# CALCULATE PIC_5 SIGNALS
# ============================================================

def _calculate_pic5_signals(
    history: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.Timestamp]:
    """
    Calculate RSI(9), one-day return and entry conditions
    through the actual Research Engine.
    """

    featured = calculate_features(
        dataframe=history,
        features=FEATURES,
    )

    signal_mask = generate_signal_mask(
        dataframe=featured,
        conditions=ENTRY_CONDITIONS,
    )

    if featured.empty:
        raise ValueError(
            "Research feature calculation returned no rows."
        )

    latest_signal_date = (
        pd.to_datetime(
            featured["TIMESTAMP"],
            errors="coerce",
        )
        .max()
        .normalize()
    )

    latest_mask = (
        pd.to_datetime(
            featured["TIMESTAMP"],
            errors="coerce",
        )
        .dt.normalize()
        .eq(latest_signal_date)
    )

    candidates = featured.loc[
        latest_mask & signal_mask
    ].copy()

    return (
        candidates,
        latest_signal_date,
    )


# ============================================================
# SAVE OUTPUT
# ============================================================

def _save_output_frame(
    dataframe: pd.DataFrame,
    recommendation_date: date,
    suffix: str = "",
) -> str:
    """
    Save output even when empty.

    This prevents an older same-day file from being mistaken
    for the current run's result.
    """

    output_folder = (
        STRATEGIES_FOLDER
        / STRATEGY_FOLDER
    )

    output_folder.mkdir(
        parents=True,
        exist_ok=True,
    )

    filename = (
        f"{STRATEGY_FOLDER}"
        f"{suffix}_"
        f"{recommendation_date.isoformat()}.csv"
    )

    output_path = (
        output_folder
        / filename
    )

    dataframe.reindex(
        columns=OUTPUT_COLUMNS
    ).to_csv(
        output_path,
        index=False,
    )

    return str(output_path)


# ============================================================
# MAIN STRATEGY
# ============================================================

def run_pic_5(
    recommendation_date: date | None = None,
    save_output_flag: bool = True,
    repository: ResearchDataRepository | None = None,
) -> dict:
    """
    Run PIC_5 using the saved Research Engine hypothesis.

    Returns:
        recommendations:
            Qualified signals with a valid same-day entry quote.

        signal_candidates:
            All qualified signals, including those for which
            a same-day yfinance quote was unavailable.

        metadata:
            Data revision, signal date, conditions and counts.
    """

    recommendation_date = (
        recommendation_date
        or datetime.now(IST).date()
    )

    repository = (
        repository
        or ResearchDataRepository()
    )

    # --------------------------------------------------------
    # 1. LOAD RESEARCH HISTORY
    # --------------------------------------------------------

    (
        history,
        signal_date,
        data_revision,
        history_start,
    ) = _load_latest_research_history(
        recommendation_date=recommendation_date,
        repository=repository,
    )

    # --------------------------------------------------------
    # 2. CALCULATE RESEARCH-ALIGNED SIGNALS
    # --------------------------------------------------------

    (
        candidates,
        calculated_signal_date,
    ) = _calculate_pic5_signals(
        history
    )

    if calculated_signal_date.date() != signal_date:
        raise ValueError(
            "Feature calculation's latest date does not match "
            "the latest Bhavcopy session: "
            f"{calculated_signal_date.date()} != {signal_date}."
        )

    # --------------------------------------------------------
    # 3. FETCH OPTIONAL ENTRY PRICE SNAPSHOTS
    # --------------------------------------------------------

    symbols = sorted(
        candidates["SYMBOL"]
        .dropna()
        .astype(str)
        .str.strip()
        .str.upper()
        .unique()
        .tolist()
    )

    quotes = _fetch_current_yfinance_prices(
        symbols=symbols,
        recommendation_date=recommendation_date,
    )

    # --------------------------------------------------------
    # 4. BUILD SIGNAL AUDIT
    # --------------------------------------------------------

    candidate_rows = []

    for _, row in candidates.iterrows():

        symbol = (
            str(row["SYMBOL"])
            .strip()
            .upper()
        )

        quote = quotes.get(
            symbol
        )

        candidate_rows.append(
            {
                "recommendation_date":
                    recommendation_date.isoformat(),

                "strategy_name":
                    STRATEGY_NAME,

                "stock_symbol":
                    symbol,

                "return_1_pct":
                    float(row["RETURN_1"]),

                "rsi_9":
                    float(row["RSI_9"]),

                "rsi_signal_date":
                    signal_date.isoformat(),

                "signal_close_price":
                    float(row["CLOSE"]),

                "entry_close_price":
                    (
                        quote["price"]
                        if quote is not None
                        else None
                    ),

                "entry_price_timestamp":
                    (
                        quote["bar_timestamp"]
                        if quote is not None
                        else None
                    ),

                "entry_price_retrieved_at":
                    (
                        quote["retrieved_at"]
                        if quote is not None
                        else None
                    ),

                "entry_price_source":
                    (
                        "yfinance_1m_close_snapshot"
                        if quote is not None
                        else "unavailable"
                    ),

                "universe_type":
                    UNIVERSE_TYPE,

                "universe_membership_basis":
                    UNIVERSE_MEMBERSHIP_BASIS,

                "data_revision":
                    data_revision,
            }
        )

    signal_candidates = pd.DataFrame(
        candidate_rows,
        columns=OUTPUT_COLUMNS,
    )

    # --------------------------------------------------------
    # 5. KEEP ONLY QUOTED ROWS FOR DOWNSTREAM ANALYSIS
    # --------------------------------------------------------

    # The existing return calculator requires a valid entry price.
    # Unquoted signals are retained in the audit CSV but are not
    # sent into the existing recommendation-analysis pipeline.

    recommendations = signal_candidates.loc[
        pd.to_numeric(
            signal_candidates["entry_close_price"],
            errors="coerce",
        ).gt(0)
    ].copy().reset_index(drop=True)

    # --------------------------------------------------------
    # 6. SAVE BOTH OUTPUTS
    # --------------------------------------------------------

    output_path = None

    signal_audit_path = None

    if save_output_flag:

        output_path = _save_output_frame(
            dataframe=recommendations,
            recommendation_date=recommendation_date,
        )

        signal_audit_path = _save_output_frame(
            dataframe=signal_candidates,
            recommendation_date=recommendation_date,
            suffix="_signals",
        )

    # --------------------------------------------------------
    # 7. METADATA
    # --------------------------------------------------------

    metadata = {
        "strategy_name":
            STRATEGY_NAME,

        "recommendation_date":
            recommendation_date.isoformat(),

        "signal_date":
            signal_date.isoformat(),

        "history_start":
            history_start.isoformat(),

        "history_end":
            signal_date.isoformat(),

        "history_rows":
            int(len(history)),

        "universe_type":
            UNIVERSE_TYPE,

        "universe_membership_basis":
            UNIVERSE_MEMBERSHIP_BASIS,

        "universe_file":
            UNIVERSE_FILE,

        "return_condition":
            f"RETURN_{RETURN_PERIOD} > {RETURN_THRESHOLD}",

        "rsi_condition":
            (
                f"{RSI_LOWER_BOUND} <= "
                f"RSI_{RSI_PERIOD} <= "
                f"{RSI_UPPER_BOUND}"
            ),

        "rsi_calculation":
            (
                "research.engine.feature_engine.calculate_features "
                "-> indicators.rsi_engine.calculate_rsi_series "
                "(Wilder smoothing)"
            ),

        "data_revision":
            data_revision,

        "output_path":
            output_path,

        "signal_audit_path":
            signal_audit_path,

        "signal_candidate_count":
            int(len(signal_candidates)),

        "recommendation_count":
            int(len(recommendations)),

        "unquoted_signal_count":
            int(
                len(signal_candidates)
                - len(recommendations)
            ),
    }

    # --------------------------------------------------------
    # 8. LOGGING
    # --------------------------------------------------------

    print(
        f"\n{STRATEGY_NAME}: "
        f"{len(recommendations)} recommendations "
        f"for signal date {signal_date.isoformat()}"
    )

    print(
        "Qualified signal candidates: "
        f"{len(signal_candidates)}"
    )

    print(
        "Candidates without same-day quote: "
        f"{metadata['unquoted_signal_count']}"
    )

    if output_path:
        print(
            f"PIC_5 output saved: {output_path}"
        )

    if signal_audit_path:
        print(
            f"PIC_5 signal audit saved: {signal_audit_path}"
        )

    return {
        "strategy_name": STRATEGY_NAME,
        "recommendations": recommendations,
        "signal_candidates": signal_candidates,
        "metadata": metadata,
    }


if __name__ == "__main__":
    run_pic_5()