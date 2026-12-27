# -*- coding: utf-8 -*-
"""
Created on Sun May 31 13:53:54 2026

@author: mohak
"""

# -*- coding: utf-8 -*-

"""
Production Strategy Orchestrator

Runs:
    1. Strategy 1
    2. Strategy 2
    3. PIC_5 - RSI_30_40

Only PIC_5 supplies final recommendations.

Strategy 1 and Strategy 2 remain active and their individual
recommendation files are retained for comparative analysis.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from strategies.strategy1.strategy1 import (
    run_strategy_1,
)

from strategies.strategy2.strategy2 import (
    run_strategy_2,
)

from strategies.pic_5_rsi_30_40.strategy import (
    run_pic_5,
)

from selector.select_best_strategy import (
    select_best_strategy,
)

from reports.final_mail_sender import (
    send_final_email,
)


# ==============================================================
# CONFIGURATION
# ==============================================================

SAVE_OUTPUT = True

IST = ZoneInfo("Asia/Kolkata")

TODAY = datetime.now(
    IST
).date()


# ==============================================================
# RUN ALL THREE STRATEGIES
# ==============================================================

strategy_results = []

# --------------------------------------------------------------
# STRATEGY 1
# --------------------------------------------------------------

strategy_1_result = run_strategy_1(
    SAVE_OUTPUT
)

strategy_results.append(
    strategy_1_result
)


# --------------------------------------------------------------
# STRATEGY 2
# --------------------------------------------------------------

strategy_2_result = run_strategy_2(
    recommendation_date=TODAY,
    history_window=60,
    save_output_flag=SAVE_OUTPUT,
)

strategy_results.append(
    strategy_2_result
)


# --------------------------------------------------------------
# PIC_5 - RSI_30_40
# --------------------------------------------------------------

pic_5_result = run_pic_5(
    recommendation_date=TODAY,
    save_output_flag=SAVE_OUTPUT,
)

strategy_results.append(
    pic_5_result
)


# ==============================================================
# SELECT FINAL RECOMMENDATIONS
# ==============================================================

final_result = select_best_strategy(
    strategy_results,
    SAVE_OUTPUT,
)


# ==============================================================
# SEND DAILY EMAIL
# ==============================================================

send_final_email(
    final_result
)