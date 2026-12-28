# -*- coding: utf-8 -*-

import pandas as pd
import pytest

from api.research.universe import (
    apply_point_in_time_universe,
    apply_research_universe,
    load_master_universe_dataframe,
)


class FakeResearchRepository:
    def __init__(self, universe: pd.DataFrame):
        self.universe = universe
        self.calls = []

    def load_csv(self, path: str, ref: str | None = None):
        self.calls.append((path, ref))
        return self.universe.copy()


def test_all_stocks_uses_current_master_universe_snapshot():
    master = pd.DataFrame({
        "SYMBOL": ["RELIANCE", "TCS", "INFY", " tcs "],
    })
    repository = FakeResearchRepository(master)

    data = pd.DataFrame({
        "SYMBOL": ["RELIANCE", "TCS", "INFY", "OLDCO"],
        "TIMESTAMP": ["2020-01-02"] * 4,
        "CLOSE": [100.0, 200.0, 300.0, 50.0],
    })

    result = apply_research_universe(
        data,
        membership_basis="current_snapshot",
        repository=repository,
        ref="data-revision-123",
    )

    assert set(result["SYMBOL"]) == {
        "RELIANCE",
        "TCS",
        "INFY",
    }
    assert repository.calls == [
        ("master_universe.csv", "data-revision-123")
    ]


def test_master_universe_loader_normalizes_and_deduplicates_symbols():
    repository = FakeResearchRepository(
        pd.DataFrame({
            "SYMBOL": [" reliance ", "TCS", "tcs", "", None],
        })
    )

    result = load_master_universe_dataframe(
        repository=repository,
        ref="data-revision-456",
    )

    assert result["SYMBOL"].tolist() == [
        "RELIANCE",
        "TCS",
    ]
    assert repository.calls == [
        ("master_universe.csv", "data-revision-456")
    ]


def test_master_universe_loader_fails_on_empty_universe():
    repository = FakeResearchRepository(
        pd.DataFrame({"SYMBOL": ["", None]})
    )

    with pytest.raises(ValueError, match="master_universe.csv"):
        load_master_universe_dataframe(repository=repository)


def test_legacy_unrestricted_point_in_time_route_is_disabled():
    data = pd.DataFrame({
        "SYMBOL": ["OLDCO"],
        "SERIES": ["EQ"],
        "TIMESTAMP": ["2020-01-02"],
        "CLOSE": [100.0],
    })

    with pytest.raises(ValueError, match="Unrestricted point-in-time"):
        apply_point_in_time_universe(data)


def test_point_in_time_membership_is_not_available_through_router():
    data = pd.DataFrame({
        "SYMBOL": ["OLDCO"],
        "SERIES": ["EQ"],
        "TIMESTAMP": ["2020-01-02"],
        "CLOSE": [100.0],
    })

    with pytest.raises(ValueError, match="Unrestricted point-in-time"):
        apply_research_universe(
            data,
            membership_basis="point_in_time",
        )


def test_session_coverage_passes_when_all_sessions_exist():
    from api.research.universe import validate_bhavcopy_session_coverage

    validate_bhavcopy_session_coverage(
        observed_dates=["2020-01-02", "2020-01-03"],
        expected_dates=["2020-01-02", "2020-01-03"],
    )


def test_session_coverage_fails_when_a_session_is_missing():
    from api.research.universe import validate_bhavcopy_session_coverage

    with pytest.raises(ValueError, match="missing 1"):
        validate_bhavcopy_session_coverage(
            observed_dates=["2020-01-02"],
            expected_dates=["2020-01-02", "2020-01-03"],
        )


def test_nifty_50_filter_uses_current_constituent_snapshot(monkeypatch):
    from api.research import universe as universe_module

    constituents = pd.DataFrame({
        "SYMBOL": ["RELIANCE", "TCS", "INFY"],
        "COMPANY_NAME": ["Reliance", "TCS", "Infosys"],
    })

    monkeypatch.setattr(
        universe_module,
        "load_nifty_50_universe_dataframe",
        lambda: constituents,
    )

    data = pd.DataFrame({
        "SYMBOL": ["RELIANCE", "TCS", "INFY", "HDFCBANK"],
        "CLOSE": [100, 200, 300, 400],
    })

    result = universe_module.apply_nifty_50_universe(data)

    assert set(result["SYMBOL"]) == {
        "RELIANCE",
        "TCS",
        "INFY",
    }
    assert "HDFCBANK" not in set(result["SYMBOL"])
