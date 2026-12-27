# -*- coding: utf-8 -*-
"""
Created on Mon Jun  8 13:47:34 2026

@author: mohak
"""

from datetime import date, timedelta

from config.paths import (
    FINAL_RECOMMENDATIONS_FOLDER,
    STRATEGIES_FOLDER,
)

from analysis.loaders.recommendation_loader import (
    load_recommendations,
)

from analysis.calculators.return_calculator import (
    calculate_returns,
)

from analysis.storage.analysis_saver import (
    save_analysis,
)

from analysis.reports.generate_excel_report import (
    generate_excel_report,
)

from analysis.reports.analysis_email_sender import (
    send_analysis_report,
    send_no_analysis_report,
)

from analysis.loaders.strategy_discovery import (
    get_strategy_folders,
)


def run_analysis(
    target_date: date,
) -> None:

    print(
        f"\nRunning weekly analysis for recommendation date: "
        f"{target_date}"
    )

    # ----------------------------------------------------------
    # LOAD FINAL RECOMMENDATIONS
    # ----------------------------------------------------------

    final_df = load_recommendations(
        FINAL_RECOMMENDATIONS_FOLDER,
        "final_recommendations",
        target_date,
    )

    # ----------------------------------------------------------
    # LOAD INDIVIDUAL STRATEGY RECOMMENDATIONS
    # ----------------------------------------------------------

    strategy_folders = get_strategy_folders(
        STRATEGIES_FOLDER
    )

    strategy_dfs = {}

    for strategy_folder in strategy_folders:

        strategy_name = strategy_folder.name

        strategy_df = load_recommendations(
            strategy_folder,
            strategy_name,
            target_date,
        )

        strategy_dfs[strategy_name] = strategy_df

    all_strategies_empty = all(
        dataframe.empty
        for dataframe in strategy_dfs.values()
    )

    # ----------------------------------------------------------
    # NO DATA
    # ----------------------------------------------------------

    if final_df.empty and all_strategies_empty:

        print(
            "\nNo recommendation files found for the target date."
        )

        send_no_analysis_report()

        return

    # ----------------------------------------------------------
    # FINAL RECOMMENDATION ANALYSIS
    # ----------------------------------------------------------

    final_analysis_df = calculate_returns(
        final_df
    )

    # ----------------------------------------------------------
    # INDIVIDUAL STRATEGY ANALYSIS
    # ----------------------------------------------------------

    strategy_analysis_dfs = {}

    for strategy_name, strategy_df in strategy_dfs.items():

        strategy_analysis_dfs[strategy_name] = (
            calculate_returns(
                strategy_df
            )
        )

    # ----------------------------------------------------------
    # SAVE FINAL ANALYSIS
    # ----------------------------------------------------------

    save_analysis(
        final_analysis_df,
        "final_recommendations",
    )

    # ----------------------------------------------------------
    # SAVE INDIVIDUAL STRATEGY ANALYSIS
    # ----------------------------------------------------------

    for strategy_name, analysis_df in (
        strategy_analysis_dfs.items()
    ):

        save_analysis(
            analysis_df,
            strategy_name,
        )

    # ----------------------------------------------------------
    # GENERATE EXCEL REPORT
    # ----------------------------------------------------------

    report_path = generate_excel_report(
        final_analysis_df,
        strategy_analysis_dfs,
    )

    # ----------------------------------------------------------
    # EMAIL
    # ----------------------------------------------------------

    strategy_names = [
        strategy_name
        for strategy_name, analysis_df
        in strategy_analysis_dfs.items()
        if not analysis_df.empty
    ]

    send_analysis_report(
        report_path,
        strategy_names,
    )


def main() -> None:

    # Analyse the recommendation file from exactly seven
    # calendar days earlier.
    target_date = (
        date.today()
        - timedelta(days=7)
    )

    run_analysis(
        target_date
    )


if __name__ == "__main__":
    main()