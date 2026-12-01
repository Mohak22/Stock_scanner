# -*- coding: utf-8 -*-
"""
Created on Sat Nov 28 22:11:55 2026

@author: mohak
"""


from __future__ import annotations

import re
import unicodedata

import pandas as pd


UNIVERSE_COLUMNS = {
    "macro_sector": "MACRO_ECONOMIC_SECTOR",
    "sector": "SECTOR",
    "industry": "INDUSTRY",
    "basic_industry": "BASIC_INDUSTRY",
}

# Alias groups are candidate labels, not hardcoded stock constituents.
# A group is accepted only if it resolves to exactly one value in the
# actual classification column.
_ALIAS_GROUPS = {
    "sector": [
        {"it", "information technology", "information tech"},
        {"fmcg", "fast moving consumer goods"},
        {"bank", "banks", "banking"},
        {"auto", "automobile", "automobiles", "automotive"},
        {"pharma", "pharmaceutical", "pharmaceuticals"},
        {"financial", "financials", "financial services"},
        {"oil and gas", "oil gas", "oil & gas"},
    ],
    "macro_sector": [
        {"it", "information technology", "information tech"},
        {"fmcg", "fast moving consumer goods"},
        {"financial", "financials", "financial services"},
        {"oil and gas", "oil gas", "oil & gas"},
    ],
    "industry": [
        {"it", "information technology", "information tech"},
        {"bank", "banks", "banking"},
        {"pharma", "pharmaceutical", "pharmaceuticals"},
        {"auto", "automobile", "automobiles", "automotive"},
    ],
    "basic_industry": [
        {"it", "information technology", "information tech"},
        {"bank", "banks", "banking"},
        {"pharma", "pharmaceutical", "pharmaceuticals"},
        {"auto", "automobile", "automobiles", "automotive"},
    ],
}


def normalize_classification(value: object) -> str:
    """Normalize labels for comparison without changing stored labels."""
    if value is None:
        return ""

    text = unicodedata.normalize("NFKC", str(value))
    text = text.casefold().strip()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _alias_equivalents(universe_type: str, query: str) -> set[str]:
    normalized_query = normalize_classification(query)

    for group in _ALIAS_GROUPS.get(universe_type, []):
        normalized_group = {
            normalize_classification(item) for item in group
        }

        if normalized_query in normalized_group:
            return normalized_group

    return {normalized_query}


def resolve_classification_value(
    *,
    dataframe: pd.DataFrame,
    universe_type: str,
    requested_value: str,
) -> str:
    """
    Resolve a user-provided classification to one canonical dataset label.

    Matching is deterministic:
      1. normalized exact match;
      2. explicitly declared alias match;
      3. otherwise fail with available choices.

    Never uses fuzzy matching to silently select a classification.
    """
    if universe_type not in UNIVERSE_COLUMNS:
        raise ValueError(
            f"Unsupported classification universe: {universe_type}"
        )

    column = UNIVERSE_COLUMNS[universe_type]

    if column not in dataframe.columns:
        raise ValueError(
            f"Research universe is missing classification column '{column}'."
        )

    if not requested_value or not requested_value.strip():
        raise ValueError(
            f"A value is required for {universe_type}."
        )

    available = (
        dataframe[column]
        .dropna()
        .astype(str)
        .str.strip()
    )

    available = sorted(
        value for value in available.unique() if value
    )

    if not available:
        raise ValueError(
            f"No classification values are available for {universe_type}."
        )

    normalized_query = normalize_classification(requested_value)

    exact_matches = [
        value for value in available
        if normalize_classification(value) == normalized_query
    ]

    if len(exact_matches) == 1:
        return exact_matches[0]

    equivalents = _alias_equivalents(
        universe_type,
        requested_value,
    )

    alias_matches = [
        value for value in available
        if normalize_classification(value) in equivalents
    ]

    if len(alias_matches) == 1:
        return alias_matches[0]

    if len(alias_matches) > 1:
        raise ValueError(
            f"'{requested_value}' is ambiguous for {universe_type}. "
            f"Matching classifications: {alias_matches}. "
            "Please specify the exact classification."
        )

    # Helpful suggestions are informational only. They are never
    # automatically selected.
    query_tokens = set(normalized_query.split())

    suggestions = []
    for value in available:
        candidate_tokens = set(normalize_classification(value).split())
        if query_tokens & candidate_tokens:
            suggestions.append(value)

    suggestions = suggestions[:8]

    detail = (
        f"'{requested_value}' was not found in {universe_type}."
    )

    if suggestions:
        detail += f" Possible matches: {suggestions}."
    else:
        detail += f" Available values: {available[:20]}."

    raise ValueError(detail)
