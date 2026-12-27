# -*- coding: utf-8 -*-
"""
Created on Sun Jun 14 14:31:30 2026

@author: mohak
"""

# -*- coding: utf-8 -*-

from datetime import date

import pandas as pd

from config.paths import (
    DATA_REPOSITORY,
)


def save_analysis(
    analysis_df: pd.DataFrame,
    strategy_name: str,
) -> None:

    output_folder = (
        DATA_REPOSITORY
        / "analysis"
        / strategy_name
    )

    output_folder.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_file = (
        output_folder
        / f"analysis_{date.today()}.xlsx"
    )

    columns_to_remove = [
        "strategy_name",
        "nifty_50_price",
        "sector_price",
        "ema_50",
        "rsi_9",
        "previous_rsi_14",
        "entry_price_timestamp",
        "entry_price_retrieved_at",
        "entry_price_source",
        "rsi_signal_date",
    ]

    output_df = analysis_df.drop(
        columns=columns_to_remove,
        errors="ignore",
    )

    output_df.to_excel(
        output_file,
        index=False,
    )

    print(
        f"\nAnalysis saved: {output_file}"
    )