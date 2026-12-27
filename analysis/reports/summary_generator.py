# -*- coding: utf-8 -*-
"""
Created on Sun Jun 14 14:28:08 2026

@author: mohak
"""

import pandas as pd


def _safe_mean(
    dataframe: pd.DataFrame,
    column: str,
):
    if (
        dataframe is None
        or dataframe.empty
        or column not in dataframe.columns
    ):
        return None

    values = pd.to_numeric(
        dataframe[column],
        errors="coerce",
    ).dropna()

    if values.empty:
        return None

    return round(
        float(values.mean()),
        2,
    )


def _safe_win_rate(
    dataframe: pd.DataFrame,
    column: str,
):
    if (
        dataframe is None
        or dataframe.empty
        or column not in dataframe.columns
    ):
        return None

    values = pd.to_numeric(
        dataframe[column],
        errors="coerce",
    ).dropna()

    if values.empty:
        return None

    return round(
        float((values > 0).mean() * 100),
        2,
    )


def create_summary(
    analysis_df: pd.DataFrame,
    strategy_name: str,
) -> pd.DataFrame:

    if (
        analysis_df is None
        or analysis_df.empty
    ):

        return pd.DataFrame(
            {
                "strategy_name": [strategy_name],
                "total_picks": [0],

                "avg_btst_return_pct": [None],
                "btst_win_rate_pct": [None],
                "avg_btst_outperformance_pct": [None],

                "avg_7d_return_pct": [None],
                "return_7d_win_rate_pct": [None],
                "avg_7d_outperformance_pct": [None],

                "avg_managed_net_return_pct": [None],
                "managed_exit_win_rate_pct": [None],
                "managed_exit_count": [0],

                "avg_highest_return_pct": [None],
                "avg_lowest_return_pct": [None],
            }
        )

    managed_exit_count = 0

    if "managed_exit_price" in analysis_df.columns:

        managed_exit_count = int(
            pd.to_numeric(
                analysis_df["managed_exit_price"],
                errors="coerce",
            ).notna().sum()
        )

    return pd.DataFrame(
        {
            "strategy_name": [strategy_name],

            "total_picks": [
                len(analysis_df)
            ],

            # --------------------------------------------------
            # BTST
            # --------------------------------------------------

            "avg_btst_return_pct": [
                _safe_mean(
                    analysis_df,
                    "btst_return_pct",
                )
            ],

            "btst_win_rate_pct": [
                _safe_win_rate(
                    analysis_df,
                    "btst_return_pct",
                )
            ],

            "avg_btst_outperformance_pct": [
                _safe_mean(
                    analysis_df,
                    "btst_outperformance_pct",
                )
            ],

            # --------------------------------------------------
            # SEVEN CALENDAR DAYS
            # --------------------------------------------------

            "avg_7d_return_pct": [
                _safe_mean(
                    analysis_df,
                    "return_7d_pct",
                )
            ],

            "return_7d_win_rate_pct": [
                _safe_win_rate(
                    analysis_df,
                    "return_7d_pct",
                )
            ],

            "avg_7d_outperformance_pct": [
                _safe_mean(
                    analysis_df,
                    "outperformance_7d_pct",
                )
            ],

            # --------------------------------------------------
            # MANAGED EXIT
            # --------------------------------------------------

            "avg_managed_net_return_pct": [
                _safe_mean(
                    analysis_df,
                    "managed_net_return_pct",
                )
            ],

            "managed_exit_win_rate_pct": [
                _safe_win_rate(
                    analysis_df,
                    "managed_net_return_pct",
                )
            ],

            "managed_exit_count": [
                managed_exit_count
            ],

            # --------------------------------------------------
            # PRICE EXTREMES OVER SEVEN CALENDAR DAYS
            # --------------------------------------------------

            "avg_highest_return_pct": [
                _safe_mean(
                    analysis_df,
                    "highest_return_pct",
                )
            ],

            "avg_lowest_return_pct": [
                _safe_mean(
                    analysis_df,
                    "lowest_return_pct",
                )
            ],
        }
    )