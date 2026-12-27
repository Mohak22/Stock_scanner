# -*- coding: utf-8 -*-
"""
Created on Sun Jun 14 14:35:19 2026

@author: mohak
"""

import pandas as pd

from datetime import date
from pathlib import Path

from analysis.reports.excel_formatter import (
    autofit_columns,
)

from analysis.reports.summary_generator import (
    create_summary,
)

from config.paths import (
    REPORT_FOLDER,
)


def generate_excel_report(
    final_analysis_df: pd.DataFrame,
    strategy_analysis_dfs: dict,
) -> Path:

    # These are source/diagnostic fields. They remain in the
    # daily strategy CSV for auditability, but are not repeated
    # in the weekly analysis workbook.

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

    report_path = (
        REPORT_FOLDER
        / f"analysis_report_{date.today()}.xlsx"
    )

    report_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    # ----------------------------------------------------------
    # SUMMARY
    # ----------------------------------------------------------

    summary_dfs = [
        create_summary(
            final_analysis_df,
            "final_recommendations",
        )
    ]

    for strategy_name, analysis_df in (
        strategy_analysis_dfs.items()
    ):

        summary_dfs.append(
            create_summary(
                analysis_df,
                strategy_name,
            )
        )

    summary_df = pd.concat(
        summary_dfs,
        ignore_index=True,
    )

    # ----------------------------------------------------------
    # WORKBOOK
    # ----------------------------------------------------------

    with pd.ExcelWriter(
        report_path,
        engine="openpyxl",
    ) as writer:

        summary_df.to_excel(
            writer,
            sheet_name="Summary",
            index=False,
        )

        # ------------------------------------------------------
        # FINAL RECOMMENDATIONS
        # ------------------------------------------------------

        final_output = final_analysis_df.drop(
            columns=columns_to_remove,
            errors="ignore",
        )

        final_output.to_excel(
            writer,
            sheet_name="Final_Recommendations",
            index=False,
        )

        # ------------------------------------------------------
        # INDIVIDUAL STRATEGIES
        # ------------------------------------------------------

        for strategy_name, analysis_df in (
            strategy_analysis_dfs.items()
        ):

            if analysis_df.empty:
                continue

            strategy_output = analysis_df.drop(
                columns=columns_to_remove,
                errors="ignore",
            )

            # Excel sheet names have a 31-character limit.
            sheet_name = strategy_name[:31]

            strategy_output.to_excel(
                writer,
                sheet_name=sheet_name,
                index=False,
            )

        # ------------------------------------------------------
        # FORMAT
        # ------------------------------------------------------

        for worksheet in writer.book.worksheets:

            autofit_columns(
                worksheet
            )

    print(
        f"\nWeekly analysis workbook generated: {report_path}"
    )

    return report_path