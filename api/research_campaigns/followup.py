# -*- coding: utf-8 -*-
"""
Created on Mon Nov 30 01:14:46 2026

@author: mohak
"""


"""Generate a campaign follow-up proposal using the existing LangGraph Designer."""

from __future__ import annotations

from typing import Any

from api.research.models import ResearchRequest
from api.research_campaigns.evidence import (
    development_validation_evidence,
)
from api.research_workflow.graph import run_follow_up_research_design


class CampaignFollowUpError(RuntimeError):
    """Raised when a campaign follow-up cannot be safely designed."""


def build_followup_design(
    *,
    session_id: str,
    campaign: dict[str, Any],
    previous_ledger: dict[str, Any],
) -> dict[str, Any]:
    """
    Generate one follow-up proposal from a completed campaign experiment.

    This function:
    - Requires a completed, approved previous ledger entry.
    - Uses the existing LangGraph follow-up Designer.
    - Passes only development and validation evidence.
    - Does not execute, approve, or persist the proposal.
    """

    if previous_ledger.get("status") != "completed":
        raise CampaignFollowUpError(
            "A follow-up requires a completed previous experiment."
        )

    if previous_ledger.get("approval_status") != "approved":
        raise CampaignFollowUpError(
            "A follow-up requires an approved previous experiment."
        )

    proposal_data = previous_ledger.get("proposal")

    if not isinstance(proposal_data, dict):
        raise CampaignFollowUpError(
            "The previous ledger entry has no valid proposal."
        )

    previous_request_data = proposal_data.get("research_request")

    if not isinstance(previous_request_data, dict):
        raise CampaignFollowUpError(
            "The previous proposal has no ResearchRequest."
        )

    try:
        previous_request = ResearchRequest.model_validate(
            previous_request_data
        )
    except Exception as exc:
        raise CampaignFollowUpError(
            "The previous ResearchRequest could not be validated."
        ) from exc

    evidence = development_validation_evidence(
        previous_ledger.get("evidence_summary")
    )

    previous_experiment_id = (
        (previous_ledger.get("decision") or {}).get("experiment_id")
        or previous_ledger.get("github_experiment_id")
    )

    previous_ledger_id = previous_ledger.get("id")

    if not previous_ledger_id:
        raise CampaignFollowUpError(
            "The previous ledger entry has no ID."
        )

    campaign_id = campaign.get("id")

    if not campaign_id:
        raise CampaignFollowUpError(
            "The campaign has no ID."
        )

    user_message = (
        "Design the next controlled experiment in this approved research "
        "campaign. Use only the supplied development and validation "
        "evidence. Do not use, infer, request, or attempt to optimise "
        "against final-holdout results. Preserve the campaign's original "
        "hypothesis family, research universe, and protected time periods. "
        "Propose a meaningful next experiment only if the evidence "
        "supports one. If no defensible next experiment exists, ask for "
        "clarification rather than inventing a research direction."
    )

    result = run_follow_up_research_design(
        session_id=str(session_id),
        user_message=user_message,
        conversation_history=[],
        prior_research_request=previous_request.model_dump(mode="json"),
        evidence_summary=evidence,
        previous_experiment_id=(
            str(previous_experiment_id)
            if previous_experiment_id
            else None
        ),
        previous_ledger_id=str(previous_ledger_id),
    )

    status = result.get("status")

    if status not in {
        "proposal_validated",
        "needs_clarification",
        "validation_failed",
    }:
        raise CampaignFollowUpError(
            f"Unexpected follow-up Designer status: {status!r}"
        )

    # Return only the fields needed by the campaign orchestrator.
    # Persistence and approval remain separate steps.
    return {
        "status": status,
        "campaign_id": str(campaign_id),
        "previous_ledger_id": str(previous_ledger_id),
        "previous_experiment_id": (
            str(previous_experiment_id)
            if previous_experiment_id
            else None
        ),
        "research_question": result.get("research_question", ""),
        "hypothesis": result.get("hypothesis", ""),
        "rationale": result.get("rationale", ""),
        "expected_learning": result.get("expected_learning", ""),
        "experiment_type": result.get("experiment_type"),
        "confidence": result.get("confidence", "medium"),
        "validated_request": result.get("validated_request"),
        "validation_errors": result.get("validation_errors") or [],
        "assistant_message": result.get("assistant_message", ""),
        "usage": result.get("usage") or {},
    }
