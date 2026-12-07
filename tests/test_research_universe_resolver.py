# -*- coding: utf-8 -*-
"""
Created on Sat Nov 28 22:17:19 2026

@author: mohak
"""


import pandas as pd
import pytest

from api.research.universe_resolver import (
    normalize_classification,
    resolve_classification_value,
)


@pytest.fixture
def universe():
    return pd.DataFrame({
        "SYMBOL": ["A", "B", "C", "D"],
        "SECTOR": [
            "Information Technology",
            "Financial Services",
            "Automobile",
            "Pharmaceuticals",
        ],
        "INDUSTRY": [
            "IT Services",
            "Banking",
            "Automobiles",
            "Pharmaceuticals",
        ],
        "MACRO_ECONOMIC_SECTOR": [
            "Information Technology",
            "Financial Services",
            "Consumer Discretionary",
            "Healthcare",
        ],
        "BASIC_INDUSTRY": [
            "Software",
            "Private Sector Banks",
            "Passenger Cars",
            "Pharmaceuticals",
        ],
    })


def test_normalization_ignores_case_and_punctuation():
    assert normalize_classification("  Oil & Gas ") == "oil and gas"


def test_exact_sector_match(universe):
    result = resolve_classification_value(
        dataframe=universe,
        universe_type="sector",
        requested_value="Financial Services",
    )
    assert result == "Financial Services"


def test_it_alias_resolves_to_dataset_value(universe):
    result = resolve_classification_value(
        dataframe=universe,
        universe_type="sector",
        requested_value="IT",
    )
    assert result == "Information Technology"


def test_pharma_alias_resolves(universe):
    result = resolve_classification_value(
        dataframe=universe,
        universe_type="industry",
        requested_value="pharma",
    )
    assert result == "Pharmaceuticals"


def test_matching_is_not_case_sensitive(universe):
    result = resolve_classification_value(
        dataframe=universe,
        universe_type="sector",
        requested_value="financial SERVICES",
    )
    assert result == "Financial Services"


def test_unknown_classification_fails(universe):
    with pytest.raises(ValueError, match="not found"):
        resolve_classification_value(
            dataframe=universe,
            universe_type="sector",
            requested_value="Renewable Energy",
        )


def test_empty_classification_fails(universe):
    with pytest.raises(ValueError, match="required"):
        resolve_classification_value(
            dataframe=universe,
            universe_type="sector",
            requested_value=" ",
        )


def test_missing_column_fails(universe):
    with pytest.raises(ValueError, match="missing classification column"):
        resolve_classification_value(
            dataframe=universe.drop(columns=["SECTOR"]),
            universe_type="sector",
            requested_value="IT",
        )
