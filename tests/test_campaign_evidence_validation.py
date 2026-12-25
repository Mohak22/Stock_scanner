# -*- coding: utf-8 -*-
"""
Created on Thu Dec 24 13:14:00 2026

@author: mohak
"""


import pytest

from api.research_campaigns.evidence import (
    validate_recommendation_evidence_refs,
)


def make_evidence():
    return {
        "stages": {
            "development": {
                "performance": {
                    "T+5": {
                        "average_return": 1.2,
                        "observations": 100,
                    },
                },
            },
            "validation": {
                "performance": {
                    "T+5": {
                        "average_return": 0.8,
                        "observations": 60,
                    },
                },
            },
            "final_holdout": {
                "performance": {
                    "T+5": {
                        "average_return": 9.9,
                    },
                },
            },
        },
    }


def valid_refs():
    return [
        "stages.development.performance.T+5.average_return",
        "stages.validation.performance.T+5.average_return",
    ]


def test_valid_development_and_validation_references_pass():
    validate_recommendation_evidence_refs(
        make_evidence(),
        valid_refs(),
    )


def test_fabricated_reference_is_rejected():
    refs = valid_refs()
    refs.append("stages.validation.performance.T+5.fabricated")

    with pytest.raises(ValueError, match="Unsupported or unresolved"):
        validate_recommendation_evidence_refs(
            make_evidence(),
            refs,
        )


def test_null_evidence_reference_is_rejected():
    evidence = make_evidence()
    evidence["stages"]["validation"]["performance"]["T+5"][
        "average_return"
    ] = None

    with pytest.raises(ValueError, match="null value"):
        validate_recommendation_evidence_refs(
            evidence,
            valid_refs(),
        )


def test_final_holdout_reference_is_rejected():
    refs = [
        "stages.development.performance.T+5.average_return",
        "stages.final_holdout.performance.T+5.average_return",
    ]

    with pytest.raises(ValueError, match="development and validation"):
        validate_recommendation_evidence_refs(
            make_evidence(),
            refs,
        )


def test_validation_reference_is_mandatory():
    refs = [
        "stages.development.performance.T+5.average_return",
    ]

    with pytest.raises(ValueError, match="validation evidence"):
        validate_recommendation_evidence_refs(
            make_evidence(),
            refs,
        )


def test_duplicate_references_are_rejected():
    refs = valid_refs()
    refs.append(refs[0])

    with pytest.raises(ValueError, match="duplicates"):
        validate_recommendation_evidence_refs(
            make_evidence(),
            refs,
        )


def test_more_than_eight_references_are_rejected():
    refs = valid_refs() + [
        f"stages.development.performance.T+5.metric_{i}"
        for i in range(7)
    ]

    with pytest.raises(ValueError, match="at most 8"):
        validate_recommendation_evidence_refs(
            make_evidence(),
            refs,
        )


def test_missing_evidence_summary_fails_closed():
    with pytest.raises(ValueError, match="evidence summary"):
        validate_recommendation_evidence_refs(
            None,
            valid_refs(),
        )
