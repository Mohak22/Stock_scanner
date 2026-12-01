from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Mon Nov 30 01:15:54 2026

@author: mohak
"""


"""Deterministic campaign progression policy."""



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


def decide_campaign_next_step(
    campaign: dict[str, Any],
    *,
    proposed_status: str,
    completed_experiments: int | None = None,
) -> dict[str, Any]:
    """
    Decide what happens after a follow-up Designer invocation.

    This function only decides the next workflow action.
    It never approves, queues, or executes an experiment.
    """

    if campaign.get("status") in TERMINAL_STATUSES:
        return {
            "action": "stop",
            "campaign_status": campaign.get("status"),
            "reason": "The campaign is already terminal.",
        }

    if proposed_status not in VALID_DESIGN_STATUSES:
        raise ValueError(
            f"Unsupported Designer status: {proposed_status!r}"
        )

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

    if proposed_status == "needs_clarification":
        return {
            "action": "pause",
            "campaign_status": "paused",
            "reason": "The Designer needs clarification before proposing another experiment.",
        }

    if proposed_status == "validation_failed":
        return {
            "action": "pause",
            "campaign_status": "paused",
            "reason": "The follow-up proposal failed deterministic validation.",
        }

    mode = campaign.get("mode")

    if mode == "auto":
        return {
            "action": "auto_queue",
            "campaign_status": "running",
            "reason": (
                "The initial approval authorizes the next validated "
                "experiment within the campaign limit."
            ),
        }

    if mode == "semi_auto":
        return {
            "action": "awaiting_human_approval",
            "campaign_status": "proposing_next",
            "reason": (
                "Semi-auto mode requires separate approval for each "
                "follow-up experiment."
            ),
        }

    raise ValueError(f"Unsupported campaign mode: {mode!r}")
