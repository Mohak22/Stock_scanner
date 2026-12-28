
from __future__ import annotations

# -*- coding: utf-8 -*-
"""
Created on Sun Aug 30 13:25:46 2026

@author: mohak
"""

"""
Research Universe API

Supported research universes:

    all_stocks
    macro_sector
    sector
    industry
    basic_industry
    major_stocks       -> current Nifty 500
    nifty_50           -> current Nifty 50
    symbols

Index constituent universes use current snapshots, not
point-in-time historical membership.
"""

import pandas as pd

from api.data.github_data import ResearchDataRepository


RESEARCH_UNIVERSE_PATH = "research_universe.csv"

# Current eligible stock list generated from recent Bhavcopy liquidity.
MASTER_UNIVERSE_PATH = "master_universe.csv"

MAJOR_STOCKS_UNIVERSE_PATH = "raw/nifty_500_universe.csv"

NIFTY_50_UNIVERSE_PATH = "raw/raw/nifty_50_universe.csv"


def _normalise_symbols(dataframe: pd.DataFrame) -> pd.DataFrame:
    if "SYMBOL" not in dataframe.columns:
        raise ValueError(
            "Research universe data must contain a SYMBOL column."
        )

    dataframe = dataframe.copy()

    dataframe["SYMBOL"] = (
        dataframe["SYMBOL"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )

    dataframe = dataframe[
        dataframe["SYMBOL"].ne("")
    ].copy()

    return dataframe


def _load_constituent_universe(path: str, name: str) -> pd.DataFrame:
    repository = ResearchDataRepository()

    dataframe = repository.load_csv(path)
    dataframe = _normalise_symbols(dataframe)

    dataframe = (
        dataframe.drop_duplicates(subset=["SYMBOL"])
        .sort_values("SYMBOL")
        .reset_index(drop=True)
    )

    if dataframe.empty:
        raise ValueError(f"{name} universe is empty.")

    return dataframe


def load_master_universe_dataframe(
    repository: ResearchDataRepository | None = None,
    ref: str | None = None,
) -> pd.DataFrame:
    """
    Load the current eligible universe from STOCK_SCANNER_DATA.

    The optional Git ref lets the research executor pin this file
    to the same data-repository revision as the Bhavcopy history.
    """
    repository = repository or ResearchDataRepository()

    dataframe = repository.load_csv(
        MASTER_UNIVERSE_PATH,
        ref=ref,
    )

    dataframe = _normalise_symbols(dataframe)

    dataframe = (
        dataframe.drop_duplicates(subset=["SYMBOL"])
        .sort_values("SYMBOL")
        .reset_index(drop=True)
    )

    if dataframe.empty:
        raise ValueError(
            "The current master_universe.csv contains no valid symbols."
        )

    return dataframe


def load_research_universe_dataframe() -> pd.DataFrame:
    repository = ResearchDataRepository()

    dataframe = repository.load_csv(
        RESEARCH_UNIVERSE_PATH
    )

    dataframe = _normalise_symbols(dataframe)

    return (
        dataframe.drop_duplicates(subset=["SYMBOL"])
        .reset_index(drop=True)
    )


def load_major_stocks_universe_dataframe() -> pd.DataFrame:
    return _load_constituent_universe(
        MAJOR_STOCKS_UNIVERSE_PATH,
        "Nifty 500",
    )


def load_nifty_50_universe_dataframe() -> pd.DataFrame:
    return _load_constituent_universe(
        NIFTY_50_UNIVERSE_PATH,
        "Nifty 50",
    )


def get_research_universe_symbols() -> set[str]:
    dataframe = load_research_universe_dataframe()
    return set(dataframe["SYMBOL"].tolist())


def load_research_universe() -> list[dict]:
    dataframe = load_research_universe_dataframe()
    dataframe = dataframe.fillna("")
    return dataframe.to_dict(orient="records")


def get_research_universe() -> dict:
    rows = load_research_universe()

    master_universe = load_master_universe_dataframe()
    major_stocks = load_major_stocks_universe_dataframe()
    nifty_50 = load_nifty_50_universe_dataframe()

    return {
        "universe": rows,
        "total_stocks": len(rows),
        "master_universe_total": len(master_universe),
        "major_stocks_total": len(major_stocks),
        "nifty_50_total": len(nifty_50),
        "membership_basis": "current_snapshot_not_point_in_time",
    }


def apply_current_snapshot_universe(
    dataframe: pd.DataFrame,
    repository: ResearchDataRepository | None = None,
    ref: str | None = None,
) -> pd.DataFrame:
    """Backward-compatible alias for the current master universe."""
    return apply_master_universe(
        dataframe,
        repository=repository,
        ref=ref,
    )


def apply_major_stocks_universe(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    universe = load_major_stocks_universe_dataframe()

    symbols = set(universe["SYMBOL"].tolist())

    return dataframe[
        dataframe["SYMBOL"].isin(symbols)
    ].copy()


def apply_nifty_50_universe(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    universe = load_nifty_50_universe_dataframe()

    symbols = set(universe["SYMBOL"].tolist())

    return dataframe[
        dataframe["SYMBOL"].isin(symbols)
    ].copy()


def apply_point_in_time_universe(
    dataframe: pd.DataFrame,
) -> pd.DataFrame:
    """
    Legacy unrestricted-universe route is intentionally disabled.

    Research requests must use the current master_universe.csv
    snapshot through apply_research_universe().
    """
    raise ValueError(
        "Unrestricted point-in-time all-stocks research is disabled. "
        "Use all_stocks with current_snapshot membership, which applies "
        "STOCK_SCANNER_DATA/master_universe.csv."
    )


def validate_bhavcopy_session_coverage(
    observed_dates,
    expected_dates,
) -> None:
    """
    Fail closed when historical bhavcopy lacks a session represented
    in the NIFTY 50 benchmark.
    """

    observed = pd.DatetimeIndex(
        pd.to_datetime(
            list(observed_dates),
            errors="coerce",
        )
    ).dropna().normalize()

    expected = pd.DatetimeIndex(
        pd.to_datetime(
            list(expected_dates),
            errors="coerce",
        )
    ).dropna().normalize()

    missing_dates = sorted(
        set(expected) - set(observed)
    )

    if missing_dates:
        examples = [
            item.strftime("%Y-%m-%d")
            for item in missing_dates[:10]
        ]

        raise ValueError(
            f"Historical bhavcopy is missing {len(missing_dates)} "
            "benchmark trading session(s). "
            f"First missing dates: {examples}. "
            "Repair or verify the archive before trusting this "
            "point-in-time research result."
        )


def apply_master_universe(
    dataframe: pd.DataFrame,
    repository: ResearchDataRepository | None = None,
    ref: str | None = None,
) -> pd.DataFrame:
    """
    Filter historical Bhavcopy rows to the current master universe.

    This intentionally applies today's eligible-symbol snapshot to
    every requested historical date. Historical results can therefore
    contain survivorship/universe-selection bias.
    """
    if "SYMBOL" not in dataframe.columns:
        raise ValueError(
            "Historical stock data must contain a SYMBOL column."
        )

    universe = load_master_universe_dataframe(
        repository=repository,
        ref=ref,
    )
    symbols = set(universe["SYMBOL"].tolist())

    result = dataframe.copy()
    result["SYMBOL"] = (
        result["SYMBOL"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.upper()
    )

    return result.loc[
        result["SYMBOL"].isin(symbols)
    ].copy()


def apply_research_universe(
    dataframe: pd.DataFrame,
    membership_basis: str,
    repository: ResearchDataRepository | None = None,
    ref: str | None = None,
) -> pd.DataFrame:
    if membership_basis == "current_snapshot":
        return apply_master_universe(
            dataframe,
            repository=repository,
            ref=ref,
        )

    if membership_basis == "point_in_time":
        return apply_point_in_time_universe(dataframe)

    raise ValueError(
        "Unsupported universe membership basis: "
        f"{membership_basis}"
    )
