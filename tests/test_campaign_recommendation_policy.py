# -*- coding: utf-8 -*-
"""
Created on Thu Dec 24 12:05:57 2026

@author: mohak
"""



import pytest

from api.research_campaigns.policy import decide_campaign_next_step


def make_campaign(mode="semi_auto"):
    return {
        "status": "analysing",
        "mode": mode,
        "completed_experiments": 1,
        "max_experiments": 3,
    }


def make_evidence_summary():
    return {
        "stages": {
            "development": {
                "performance": {
                    "T+5": {
                        "average_return": 1.2,
                    },
                },
            },
            "validation": {
                "performance": {
                    "T+5": {
                        "average_return": 0.8,
                    },
                },
            },
        },
    }


def make_recommendation(action="follow_up_experiment"):
    return {
        "action": action,
        "title": "Investigate validation consistency",
        "rationale": "The validation evidence supports one controlled test.",
        "research_question": "Does the observed relationship persist?",
        "hypothesis": "The relationship remains directionally consistent.",
        "single_change": "Change only the specified entry threshold.",
        "evidence_refs": [
            "stages.development.performance.T+5.average_return",
            "stages.validation.performance.T+5.average_return",
        ],
    }


def test_follow_up_recommendation_authorises_design_only():
    result = decide_campaign_next_step(
        make_campaign(),
        recommendation=make_recommendation(),
        evidence_summary=make_evidence_summary(),
        proposed_status=None,
    )

    assert result["action"] == "design_follow_up"
    assert result["campaign_status"] == "analysing"


@pytest.mark.parametrize(
    "action, expected_action, expected_status",
    [
        ("stop_research", "stop", "stopped"),
        ("collect_more_evidence", "pause", "paused"),
        ("no_recommendation", "pause", "paused"),
    ],
)
def test_non_follow_up_recommendations_block_designer(
    action,
    expected_action,
    expected_status,
):
    recommendation = make_recommendation(action)
    recommendation["research_question"] = None
    recommendation["hypothesis"] = None
    recommendation["single_change"] = None
    recommendation["evidence_refs"] = []

    result = decide_campaign_next_step(
        make_campaign(),
        recommendation=recommendation,
        evidence_summary=make_evidence_summary(),
        proposed_status=None,
    )

    assert result["action"] == expected_action
    assert result["campaign_status"] == expected_status


def test_missing_interpretation_pauses_campaign():
    result = decide_campaign_next_step(
        make_campaign(),
        recommendation=None,
        proposed_status=None,
    )

    assert result["action"] == "pause"
    assert result["campaign_status"] == "paused"


def test_final_holdout_reference_blocks_follow_up():
    recommendation = make_recommendation()
    recommendation["evidence_refs"] = [
        "stages.development.performance.T+5.average_return",
        "stages.final_holdout.performance.T+5.average_return",
    ]

    result = decide_campaign_next_step(
        make_campaign(),
        recommendation=recommendation,
        evidence_summary=make_evidence_summary(),
        proposed_status=None,
    )

    assert result["action"] == "pause"
    assert "development and validation" in result["reason"]


def test_validation_reference_is_required():
    recommendation = make_recommendation()
    recommendation["evidence_refs"] = [
        "stages.development.performance.T+5.average_return",
    ]

    result = decide_campaign_next_step(
        make_campaign(),
        recommendation=recommendation,
        evidence_summary=make_evidence_summary(),
        proposed_status=None,
    )

    assert result["action"] == "pause"
    assert "validation evidence" in result["reason"]


def test_follow_up_requires_all_recommendation_fields():
    recommendation = make_recommendation()
    recommendation["single_change"] = ""

    result = decide_campaign_next_step(
        make_campaign(),
        recommendation=recommendation,
        evidence_summary=make_evidence_summary(),
        proposed_status=None,
    )

    assert result["action"] == "pause"


def test_semi_auto_requires_human_approval_after_valid_design():
    result = decide_campaign_next_step(
        make_campaign("semi_auto"),
        recommendation=make_recommendation(),
        evidence_summary=make_evidence_summary(),
        proposed_status="proposal_validated",
    )

    assert result["action"] == "awaiting_human_approval"
    assert result["campaign_status"] == "proposing_next"


def test_auto_mode_can_queue_only_after_valid_design():
    result = decide_campaign_next_step(
        make_campaign("auto"),
        recommendation=make_recommendation(),
        evidence_summary=make_evidence_summary(),
        proposed_status="proposal_validated",
    )

    assert result["action"] == "auto_queue"
    assert result["campaign_status"] == "running"


def test_campaign_limit_still_overrides_recommendation():
    campaign = make_campaign()
    campaign["completed_experiments"] = 3

    result = decide_campaign_next_step(
        campaign,
        recommendation=make_recommendation(),
        evidence_summary=make_evidence_summary(),
        proposed_status=None,
    )

    assert result["action"] == "complete"
    assert result["campaign_status"] == "completed"
