from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Sun Dec 27 16:10:08 2026

@author: mohak
"""

"""
Daily-OHLC managed-exit evaluator.

This is a forward-testing approximation, not broker execution simulation.

The recommendation/entry date is excluded from exit evaluation because
daily OHLC cannot distinguish price movement before and after the recorded
entry time on that date.
"""

import math
from typing import Any

import pandas as pd


MANAGED_EXIT_COLUMNS = (
    "managed_exit_date",
    "managed_exit_reason",
    "managed_exit_price",
    "managed_net_return_pct",
)


def calculate_managed_exit(
    entry_price: float,
    price_df: pd.DataFrame,
    recommendation_date: Any,
    max_holding_sessions: int = 5,
) -> dict[str, Any]:
    """
    Calculate the simulated managed exit using subsequent daily OHLC bars.

    Rules
    -----
    Initial stop:
        2% below entry.

    Activation:
        Stock opens at or above +2% from entry, or reaches +2% intraday.
        If activation is only known from HIGH, the raised stop becomes
        effective from the next trading session.

    Active trailing stop:
        max(previous stop, 0.5% protected profit floor, 1% below OPEN).

    Stop detection:
        An opening gap below the previously active stop exits at OPEN.
        Otherwise, LOW is checked against the applicable stop.

    Time exit:
        CLOSE of the fifth subsequent trading session.

    Missing/incomplete OHLC data:
        Return null managed-exit fields rather than inventing an exit.
    """

    empty_result = {
        column: None
        for column in MANAGED_EXIT_COLUMNS
    }

    try:
        entry = float(entry_price)
    except (TypeError, ValueError):
        return empty_result

    if (
        not math.isfinite(entry)
        or entry <= 0
        or price_df is None
        or price_df.empty
        or max_holding_sessions <= 0
    ):
        return empty_result

    required_columns = {
        "Date",
        "Open",
        "High",
        "Low",
        "Close",
    }

    if not required_columns.issubset(price_df.columns):
        return empty_result

    try:
        signal_date = pd.Timestamp(
            recommendation_date
        ).normalize()
    except (TypeError, ValueError):
        return empty_result

    sessions = price_df.copy()

    sessions["Date"] = pd.to_datetime(
        sessions["Date"],
        errors="coerce",
    ).dt.normalize()

    sessions = (
        sessions.loc[
            sessions["Date"].notna()
            & (sessions["Date"] > signal_date)
        ]
        .sort_values("Date")
        .drop_duplicates(
            subset=["Date"],
            keep="last",
        )
        .head(max_holding_sessions)
        .reset_index(drop=True)
    )

    if sessions.empty:
        return empty_result

    initial_stop = entry * 0.98
    activation_price = entry * 1.02
    protected_profit_floor = entry * 1.005

    current_stop = initial_stop
    trailing_active = False
    current_stop_reason = "initial_sl"

    def finish(
        session: pd.Series,
        exit_price: float,
        reason: str,
    ) -> dict[str, Any]:

        exit_price = float(exit_price)

        return {
            "managed_exit_date": (
                pd.Timestamp(session["Date"])
                .date()
                .isoformat()
            ),
            "managed_exit_reason": reason,
            "managed_exit_price": round(
                exit_price,
                2,
            ),
            "managed_net_return_pct": round(
                (
                    exit_price / entry - 1.0
                ) * 100.0,
                2,
            ),
        }

    def update_trailing_stop(
        open_price: float,
    ) -> None:

        nonlocal current_stop
        nonlocal current_stop_reason

        trailing_candidate = (
            open_price * 0.99
        )

        updated_stop = max(
            current_stop,
            protected_profit_floor,
            trailing_candidate,
        )

        if updated_stop > current_stop + 1e-10:

            if (
                trailing_candidate
                >= protected_profit_floor
            ):
                current_stop_reason = "trailing_sl"

            else:
                current_stop_reason = "protected_profit"

            current_stop = updated_stop

    for _, session in sessions.iterrows():

        try:
            open_price = float(session["Open"])
            high_price = float(session["High"])
            low_price = float(session["Low"])
            close_price = float(session["Close"])

        except (TypeError, ValueError):
            return empty_result

        values = [
            open_price,
            high_price,
            low_price,
            close_price,
        ]

        if not all(
            math.isfinite(value) and value > 0
            for value in values
        ):
            return empty_result

        # ------------------------------------------------------
        # 1. GAP THROUGH THE PREVIOUSLY ACTIVE STOP
        # ------------------------------------------------------

        # A gap exit is approximated at the session OPEN because
        # the previous stop could not have been filled at its
        # level after the market opened below it.

        if open_price <= current_stop:

            return finish(
                session=session,
                exit_price=open_price,
                reason=current_stop_reason,
            )

        # ------------------------------------------------------
        # 2. TRAILING MECHANISM ALREADY ACTIVE
        # ------------------------------------------------------

        if trailing_active:

            # OPEN is known before the rest of the session.
            # Update the stop using 1% below OPEN.

            update_trailing_stop(open_price)

            # LOW is used only to detect whether the applicable
            # stop was breached.

            if low_price <= current_stop:

                return finish(
                    session=session,
                    exit_price=current_stop,
                    reason=current_stop_reason,
                )

            continue

        # ------------------------------------------------------
        # 3. TRAILING NOT YET ACTIVE
        # ------------------------------------------------------

        # Before activation, the initial stop remains active.

        if low_price <= initial_stop:

            return finish(
                session=session,
                exit_price=initial_stop,
                reason="initial_sl",
            )

        # ------------------------------------------------------
        # 4. ACTIVATION KNOWN AT THE OPEN
        # ------------------------------------------------------

        if open_price >= activation_price:

            trailing_active = True

            update_trailing_stop(open_price)

            # The updated stop is known from the OPEN, so it
            # can be checked against this session's LOW.

            if low_price <= current_stop:

                return finish(
                    session=session,
                    exit_price=current_stop,
                    reason=current_stop_reason,
                )

            continue

        # ------------------------------------------------------
        # 5. ACTIVATION OCCURRED INTRADAY
        # ------------------------------------------------------

        if high_price >= activation_price:

            # OHLC does not establish whether HIGH happened
            # before LOW. Do not test the newly raised stop
            # against today's LOW.
            #
            # The active stop calculated from today's OPEN
            # becomes effective from the next session.

            trailing_active = True

            update_trailing_stop(open_price)

    # ----------------------------------------------------------
    # 6. MAXIMUM HOLDING PERIOD
    # ----------------------------------------------------------

    # Do not create a time exit until five subsequent trading
    # sessions are actually present.

    if len(sessions) == max_holding_sessions:

        fifth_session = sessions.iloc[-1]

        return finish(
            session=fifth_session,
            exit_price=float(fifth_session["Close"]),
            reason="time_exit",
        )

    return empty_result