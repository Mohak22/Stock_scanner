# -*- coding: utf-8 -*-
"""
Created on Thu Dec 24 12:30:53 2026

@author: mohak
"""


import pytest

from api.research_assistant.recommendations import (
    build_evidence_driven_recommendation,
)

from api.research_assistant.interpretation import (
    collect_evidence_reference_paths,
)


def make_bucket(
    excess_by_horizon,
    *,
    observations=60,
    average_return=0.8,
    sample_quality="ADEQUATE",
):
    return {
        "signal_count": observations,
        "sample_quality": sample_quality,
        "net_performance": {
            horizon: {
                "observations": observations,
                "average_return": average_return,
                "average_excess_return": excess,
            }
            for horizon, excess in excess_by_horizon.items()
        },
    }


def make_stage(
    bucket,
    *,
    baseline_by_horizon=None,
):
    if baseline_by_horizon is None:
        baseline_by_horizon = {
            "T+1": 0.10,
            "T+5": 0.05,
        }

    return {
        "random_baseline": {
            "by_horizon": {
                horizon: {
                    "observations": 100,
                    "observed_mean_net_excess_return_pct": excess,
                }
                for horizon, excess in baseline_by_horizon.items()
            },
        },
        "analysis": {
            "by_feature": {
                "RSI_9": {
                    "column": "RSI_9",
                    "buckets": {
                        "50_TO_60": bucket,
                    },
                },
            },
        },
    }


def make_evidence():
    development = make_stage(
        make_bucket({
            "T+1": 0.50,
            "T+5": 0.40,
        }),
    )

    validation = make_stage(
        make_bucket({
            "T+1": 0.30,
            "T+5": 0.25,
        }),
        baseline_by_horizon={
            "T+1": 0.08,
            "T+5": 0.02,
        },
    )

    return {
        "research_config": {
            "research_question": "Test the original hypothesis",
        },
        "stages": {
            "development": development,
            "validation": validation,
            "final_holdout": {
                "analysis": {
                    "by_feature": {
                        "RSI_9": {
                            "buckets": {
                                "50_TO_60": make_bucket({
                                    "T+1": 999.0,
                                    "T+5": 999.0,
                                }),
                            },
                        },
                    },
                },
            },
        },
    }


def make_request():
    return {
        "features": [
            {
                "type": "rsi",
                "parameters": {
                    "period": 9,
                },
            },
        ],
        "evaluation_horizons": [1, 5],
    }


def test_recommendation_uses_development_and_validation_evidence():

    recommendation = build_evidence_driven_recommendation(
        evidence=make_evidence(),
        research_request=make_request(),
    )

    assert recommendation["action"] == "follow_up_experiment"

    assert recommendation["research_question"]
    assert recommendation["hypothesis"]
    assert recommendation["single_change"]

    assert "RSI(9)" in recommendation["single_change"]

    assert any(
        path.startswith("stages.development.")
        for path in recommendation["evidence_refs"]
    )

    assert any(
        path.startswith("stages.validation.")
        for path in recommendation["evidence_refs"]
    )

    assert not any(
        path.startswith("stages.final_holdout.")
        for path in recommendation["evidence_refs"]
    )


def test_recommendation_references_resolve_to_actual_evidence():

    evidence = make_evidence()

    recommendation = build_evidence_driven_recommendation(
        evidence=evidence,
        research_request=make_request(),
    )

    valid_paths = set(
        collect_evidence_reference_paths(evidence)
    )

    assert recommendation["evidence_refs"]

    assert all(
        path in valid_paths
        for path in recommendation["evidence_refs"]
    )


def test_missing_validation_returns_collect_more_evidence():

    evidence = make_evidence()
    evidence["stages"]["validation"] = None

    recommendation = build_evidence_driven_recommendation(
        evidence=evidence,
        research_request=make_request(),
    )

    assert recommendation["action"] == "collect_more_evidence"


def test_low_sample_bucket_cannot_authorise_followup():

    evidence = make_evidence()

    for stage_name in ("development", "validation"):
        bucket = (
            evidence["stages"][stage_name]
            ["analysis"]["by_feature"]["RSI_9"]
            ["buckets"]["50_TO_60"]
        )

        bucket["signal_count"] = 20
        bucket["sample_quality"] = "LOW_SAMPLE"

        for metrics in bucket["net_performance"].values():
            metrics["observations"] = 20

    recommendation = build_evidence_driven_recommendation(
        evidence=evidence,
        research_request=make_request(),
    )

    assert recommendation["action"] == "collect_more_evidence"


def test_negative_validation_performance_blocks_followup():

    evidence = make_evidence()

    bucket = (
        evidence["stages"]["validation"]
        ["analysis"]["by_feature"]["RSI_9"]
        ["buckets"]["50_TO_60"]
    )

    bucket["net_performance"]["T+1"]["average_excess_return"] = -0.2
    bucket["net_performance"]["T+5"]["average_excess_return"] = -0.1

    recommendation = build_evidence_driven_recommendation(
        evidence=evidence,
        research_request=make_request(),
    )

    assert recommendation["action"] == "no_recommendation"


def test_multiple_qualifying_buckets_are_not_arbitrarily_selected():

    evidence = make_evidence()

    for stage_name in ("development", "validation"):

        feature = (
            evidence["stages"][stage_name]
            ["analysis"]["by_feature"]["RSI_9"]
        )

        feature["buckets"]["30_TO_40"] = make_bucket({
            "T+1": 0.45,
            "T+5": 0.35,
        })

    recommendation = build_evidence_driven_recommendation(
        evidence=evidence,
        research_request=make_request(),
    )

    assert recommendation["action"] == "collect_more_evidence"
    assert "Multiple" in recommendation["title"]


def test_unrequested_feature_cannot_be_selected():

    evidence = make_evidence()

    request = {
        "features": [
            {
                "type": "close_position",
                "parameters": {},
            },
        ],
        "evaluation_horizons": [1, 5],
    }

    recommendation = build_evidence_driven_recommendation(
        evidence=evidence,
        research_request=request,
    )

    assert recommendation["action"] == "no_recommendation"


def test_insufficient_interpretation_blocks_followup():

    recommendation = build_evidence_driven_recommendation(
        evidence=make_evidence(),
        research_request=make_request(),
        interpretation_status="insufficient_evidence",
    )

    assert recommendation["action"] == "collect_more_evidence"
