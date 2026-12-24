# -*- coding: utf-8 -*-
"""
Created on Thu Dec 24 12:04:31 2026

@author: mohak
"""


from __future__ import annotations

"""Deterministic campaign progression and scientific recommendation policy."""

from typing import Any


TERMINAL_STATUSES = {
    "completed",
    "stopped",
    "failed",
}

VALID_DESIGN_STATUSES = {
    "proposal_validated",
    "needs_clarification",
    "validation_failed",
}

FOLLOW_UP_ACTION = "follow_up_experiment"


def _pause(reason: str) -> dict[str, Any]:
    return {
        "action": "pause",
        "campaign_status": "paused",
        "reason": reason,
    }


def decide_campaign_next_step(
    campaign: dict[str, Any],
    *,
    recommendation: dict[str, Any] | None,
    proposed_status: str | None = None,
    completed_experiments: int | None = None,
) -> dict[str, Any]:
    """
    Apply scientific recommendation governance and campaign limits.

    Call once before Designer invocation with proposed_status=None.
    Call again after Designer returns with its actual proposed_status.

    Only a validated follow_up_experiment recommendation can proceed.
    This function never approves, queues, or executes an experiment.
    """

    if campaign.get("status") in TERMINAL_STATUSES:
        return {
            "action": "stop",
            "campaign_status": campaign.get("status"),
            "reason": "The campaign is already terminal.",
        }

    completed = (
        int(campaign.get("completed_experiments") or 0)
        if completed_experiments is None
        else int(completed_experiments)
    )

    maximum = int(campaign.get("max_experiments") or 3)

    if maximum < 1 or maximum > 3:
        raise ValueError("Campaign maximum must be between 1 and 3.")

    if completed < 0 or completed > maximum:
        raise ValueError("Campaign completed count is outside its limit.")

    if completed >= maximum:
        return {
            "action": "complete",
            "campaign_status": "completed",
            "reason": "The campaign experiment limit has been reached.",
        }

    if not isinstance(recommendation, dict):
        return _pause(
            "No structured scientific recommendation is available. "
            "Manual review is required; no follow-up will be designed."
        )

    scientific_action = recommendation.get("action")

    if scientific_action == "stop_research":
        return {
            "action": "stop",
            "campaign_status": "stopped",
            "reason": recommendation.get("rationale")
            or "The research interpretation recommends stopping.",
        }

    if scientific_action == "collect_more_evidence":
        return _pause(
            recommendation.get("rationale")
            or "The interpretation recommends collecting more evidence."
        )

    if scientific_action == "no_recommendation":
        return _pause(
            recommendation.get("rationale")
            or "The interpretation does not justify another experiment."
        )

    if scientific_action != FOLLOW_UP_ACTION:
        return _pause(
            "The interpretation contains an unsupported next-step action."
        )

    required_fields = (
        "research_question",
        "hypothesis",
        "single_change",
    )

    missing = [
        field
        for field in required_fields
        if not isinstance(recommendation.get(field), str)
        or not recommendation[field].strip()
    ]

    if missing:
        return _pause(
            "The follow-up recommendation is incomplete: "
            + ", ".join(missing)
        )

    evidence_refs = recommendation.get("evidence_refs")

    if not isinstance(evidence_refs, list) or not evidence_refs:
        return _pause(
            "The follow-up recommendation has no supporting evidence."
        )

    allowed_prefixes = (
        "stages.development.",
        "stages.validation.",
    )

    if any(
        not isinstance(path, str)
        or not path.startswith(allowed_prefixes)
        for path in evidence_refs
    ):
        return _pause(
            "The follow-up recommendation contains prohibited evidence "
            "references. Only development and validation evidence is allowed."
        )

    if not any(
        path.startswith("stages.validation.")
        for path in evidence_refs
    ):
        return _pause(
            "A follow-up requires at least one validation evidence reference."
        )

    # First call: scientific approval to invoke the Designer.
    if proposed_status is None:
        return {
            "action": "design_follow_up",
            "campaign_status": "analysing",
            "reason": (
                "The structured interpretation supports one controlled "
                "follow-up experiment."
            ),
        }

    if proposed_status not in VALID_DESIGN_STATUSES:
        raise ValueError(
            f"Unsupported Designer status: {proposed_status!r}"
        )

    if proposed_status == "needs_clarification":
        return _pause(
            "The Designer needs clarification before proposing another experiment."
        )

    if proposed_status == "validation_failed":
        return _pause(
            "The follow-up proposal failed deterministic validation."
        )

    mode = campaign.get("mode")

    if mode == "auto":
        return {
            "action": "auto_queue",
            "campaign_status": "running",
            "reason": (
                "The scientific recommendation and deterministic proposal "
                "validation both passed. Auto mode may queue this experiment "
                "within the campaign limit."
            ),
        }

    if mode == "semi_auto":
        return {
            "action": "awaiting_human_approval",
            "campaign_status": "proposing_next",
            "reason": (
                "The scientific recommendation and deterministic proposal "
                "validation both passed. Human approval is required."
            ),
        }

    raise ValueError(f"Unsupported campaign mode: {mode!r}")
