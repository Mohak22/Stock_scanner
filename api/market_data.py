# -*- coding: utf-8 -*-
"""
Created on Sun Dec  6 15:52:08 2026

@author: mohak
"""


from __future__ import annotations

from datetime import datetime, time
from threading import Lock
from zoneinfo import ZoneInfo
import time as monotonic_time

import yfinance as yf


IST = ZoneInfo("Asia/Kolkata")

MARKET_INDICES = {
    "nifty_50": {
        "name": "NIFTY 50",
        "symbol": "^NSEI",
    },
    "nifty_bank": {
        "name": "NIFTY BANK",
        "symbol": "^NSEBANK",
    },
    "nifty_midcap": {
        "name": "NIFTY MIDCAP",
        "symbol": "NIFTY_MIDCAP_100.NS",
    },
}

_CACHE_TTL_SECONDS = 30
_cache_lock = Lock()
_cache = {
    "created_at": 0.0,
    "data": None,
}


def get_market_session(
    now: datetime | None = None,
) -> dict:
    """Return the simplified NSE session state in IST.

    This deliberately ignores exchange holidays, as requested.
    """

    current = now or datetime.now(IST)

    if current.tzinfo is None:
        current = current.replace(tzinfo=IST)
    else:
        current = current.astimezone(IST)

    if current.weekday() >= 5:
        return {
            "status": "closed",
            "label": "MARKET CLOSED",
            "color": "red",
            "timezone": "Asia/Kolkata",
            "as_of": current.isoformat(),
        }

    current_time = current.time()

    if time(9, 0) <= current_time < time(9, 15):
        status = "pre_market"
        label = "PRE-MARKET"
        color = "yellow"

    elif time(9, 15) <= current_time <= time(15, 30):
        status = "open"
        label = "MARKET OPEN"
        color = "green"

    elif time(15, 30) < current_time < time(16, 0):
        status = "post_market"
        label = "POST-MARKET"
        color = "yellow"

    else:
        status = "closed"
        label = "MARKET CLOSED"
        color = "red"

    return {
        "status": status,
        "label": label,
        "color": color,
        "timezone": "Asia/Kolkata",
        "as_of": current.isoformat(),
    }


def _get_index_quote(
    key: str,
    definition: dict,
) -> dict:
    """Fetch the latest available regular-session index data."""

    symbol = definition["symbol"]

    try:
        history = yf.Ticker(symbol).history(
            period="5d",
            interval="1m",
            auto_adjust=False,
            prepost=False,
        )

        if history.empty or "Close" not in history.columns:
            raise ValueError("Yahoo Finance returned no intraday data.")

        history = history.dropna(subset=["Close"]).copy()

        if history.empty:
            raise ValueError("No valid closing prices were returned.")

        if history.index.tz is not None:
            history.index = history.index.tz_convert(IST)

        session_closes = (
            history.groupby(history.index.date)["Close"]
            .last()
            .dropna()
        )

        if len(session_closes) < 2:
            daily_history = yf.Ticker(symbol).history(
                period="5d",
                interval="1d",
                auto_adjust=False,
            )

            if daily_history.empty:
                raise ValueError("Previous-session data is unavailable.")

            daily_closes = (
                daily_history["Close"]
                .dropna()
            )

            if len(daily_closes) < 2:
                raise ValueError("Previous close is unavailable.")

            latest_price = float(daily_closes.iloc[-1])
            previous_close = float(daily_closes.iloc[-2])
            timestamp = daily_history.index[-1]

        else:
            latest_price = float(session_closes.iloc[-1])
            previous_close = float(session_closes.iloc[-2])
            timestamp = history.index[-1]

        if latest_price <= 0 or previous_close <= 0:
            raise ValueError("Invalid index price received.")

        change = latest_price - previous_close
        change_percent = (change / previous_close) * 100

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=IST)
        else:
            timestamp = timestamp.astimezone(IST)

        age_seconds = max(
            0,
            (datetime.now(IST) - timestamp).total_seconds(),
        )

        return {
            "key": key,
            "name": definition["name"],
            "symbol": symbol,
            "price": round(latest_price, 2),
            "previous_close": round(previous_close, 2),
            "change": round(change, 2),
            "change_percent": round(change_percent, 2),
            "as_of": timestamp.isoformat(),
            "age_seconds": int(age_seconds),
            "available": True,
        }

    except Exception as exc:
        return {
            "key": key,
            "name": definition["name"],
            "symbol": symbol,
            "price": None,
            "previous_close": None,
            "change": None,
            "change_percent": None,
            "as_of": None,
            "age_seconds": None,
            "available": False,
            "error": str(exc),
        }


def get_market_overview(
    force_refresh: bool = False,
) -> dict:
    """Return cached index quotes and the current market session."""

    now = monotonic_time.monotonic()

    with _cache_lock:
        cache_age = now - _cache["created_at"]

        if (
            not force_refresh
            and _cache["data"] is not None
            and cache_age < _CACHE_TTL_SECONDS
        ):
            return _cache["data"]

        quotes = {
            key: _get_index_quote(key, definition)
            for key, definition in MARKET_INDICES.items()
        }

        result = {
            "market": get_market_session(),
            "indices": quotes,
            "source": "Yahoo Finance via yfinance",
            "cache_ttl_seconds": _CACHE_TTL_SECONDS,
            "fetched_at": datetime.now(IST).isoformat(),
        }

        _cache["created_at"] = now
        _cache["data"] = result

        return result
