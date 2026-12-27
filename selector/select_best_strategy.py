# -*- coding: utf-8 -*-
"""
Created on Sun May 31 14:17:58 2026

@author: mohak
"""

# -*- coding: utf-8 -*-

from datetime import datetime
from zoneinfo import ZoneInfo

from config.paths import (
    FINAL_RECOMMENDATIONS_FOLDER,
)


PIC_5_STRATEGY_NAME = "PIC_5 - RSI_30_40"

IST = ZoneInfo("Asia/Kolkata")


def select_best_strategy(
    strategy_results: list,
    save_output_flag: bool,
) -> dict:

    # ----------------------------------------------------------
    # FIND PIC_5 EXPLICITLY
    # ----------------------------------------------------------

    pic_5_results = [
        result
        for result in strategy_results
        if result.get("strategy_name")
        == PIC_5_STRATEGY_NAME
    ]

    if len(pic_5_results) != 1:

        raise ValueError(
            f"Expected exactly one "
            f"{PIC_5_STRATEGY_NAME!r} result. "
            f"Found {len(pic_5_results)}."
        )

    final_result = pic_5_results[0]

    recommendations = (
        final_result["recommendations"]
    )

    # ----------------------------------------------------------
    # SAVE FINAL RECOMMENDATIONS
    # ----------------------------------------------------------

    if save_output_flag:

        current_date = datetime.now(
            IST
        ).strftime("%Y-%m-%d")

        FINAL_RECOMMENDATIONS_FOLDER.mkdir(
            parents=True,
            exist_ok=True,
        )

        output_path = (
            FINAL_RECOMMENDATIONS_FOLDER
            / f"final_recommendations_{current_date}.csv"
        )

        # Write even an empty dataframe. This prevents an older
        # same-day recommendation file from becoming stale output.
        recommendations.to_csv(
            output_path,
            index=False,
        )

        print(
            f"\nPIC_5 final recommendations saved: {output_path}"
        )

    return final_result