from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Mon Nov 30 01:14:46 2026

@author: mohak
"""

"""Generate a campaign follow-up using the canonical LangGraph Designer."""

from datetime import datetime, timezone
from typing import Any

from api.research.models import ResearchRequest
from api.research_campaigns.evidence import (
    development_validation_evidence,
)
from api.research_workflow.graph import run_follow_up_research_design


class CampaignFollowUpError(RuntimeError):
    """Raised when a campaign follow-up cannot be safely designed."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _validate_recommendation(recommendation: dict) -> None:
    if not isinstance(recommendation, dict):
        raise CampaignFollowUpError(
            "A structured interpretation recommendation is required."
        )

    if recommendation.get("action") != "follow_up_experiment":
        raise CampaignFollowUpError(
            "The interpretation does not authorize a follow-up experiment."
        )

    for field in (
        "research_question",
        "hypothesis",
        "single_change",
    ):
        value = recommendation.get(field)

        if not isinstance(value, str) or not value.strip():
            raise CampaignFollowUpError(
                f"The recommendation is missing {field}."
            )

    evidence_refs = recommendation.get("evidence_refs")

    if not isinstance(evidence_refs, list) or not evidence_refs:
        raise CampaignFollowUpError(
            "The recommendation has no supporting evidence references."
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
        raise CampaignFollowUpError(
            "Follow-up design may use development and validation "
            "references only."
        )

    if not any(
        path.startswith("stages.validation.")
        for path in evidence_refs
    ):
        raise CampaignFollowUpError(
            "Follow-up design requires validation evidence."
        )


def build_followup_design(
    *,
    session_id: str,
    campaign: dict[str, Any],
    previous_ledger: dict[str, Any],
    recommendation: dict[str, Any],
) -> dict[str, Any]:
    """
    Generate a follow-up proposal from the structured interpretation.

    The interpretation determines the research direction. LangGraph
    translates that direction into a ResearchRequest, which is still
    subject to deterministic validation and campaign integrity checks.
    """

    _validate_recommendation(recommendation)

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

    request_data = proposal_data.get("research_request")

    if not isinstance(request_data, dict):
        raise CampaignFollowUpError(
            "The previous proposal has no ResearchRequest."
        )

    try:
        previous_request = ResearchRequest.model_validate(request_data)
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
    campaign_id = campaign.get("id")

    if not previous_ledger_id:
        raise CampaignFollowUpError(
            "The previous ledger entry has no ID."
        )

    if not campaign_id:
        raise CampaignFollowUpError(
            "The campaign has no ID."
        )

    started_at = _now()

    research_question = recommendation["research_question"].strip()
    hypothesis = recommendation["hypothesis"].strip()
    single_change = recommendation["single_change"].strip()

    user_message = (
        "Design one controlled follow-up experiment for this approved "
        "research campaign.\n\n"
        "SCIENTIFIC RECOMMENDATION — AUTHORITATIVE:\n"
        f"Research question: {research_question}\n"
        f"Hypothesis: {hypothesis}\n"
        f"Required isolated change: {single_change}\n\n"
        "Your proposal must directly operationalise this recommendation. "
        "Do not replace it with a different research direction, add "
        "unrelated variables, or optimise for historical returns.\n\n"
        "Use only the supplied development and validation evidence. "
        "Do not use, infer, request, or optimise against final-holdout "
        "results. Preserve the original hypothesis family, research "
        "universe, evaluation periods, signal timing and outcome protocol. "
        "Make only the one recommended change. If the recommendation "
        "cannot be implemented without violating these constraints, "
        "return needs_clarification rather than inventing an alternative."
    )

    result = run_follow_up_research_design(
        session_id=str(session_id),
        user_message=user_message,
        conversation_history=[],
        prior_research_request=previous_request.model_dump(
            mode="json"
        ),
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

    usage = result.get("usage") or {}

    return {
        "status": status,
        "campaign_id": str(campaign_id),
        "previous_ledger_id": str(previous_ledger_id),
        "previous_experiment_id": (
            str(previous_experiment_id)
            if previous_experiment_id
            else None
        ),
        "recommendation": {
            "research_question": research_question,
            "hypothesis": hypothesis,
            "single_change": single_change,
            "evidence_refs": list(recommendation["evidence_refs"]),
        },
        "research_question": result.get("research_question", ""),
        "hypothesis": result.get("hypothesis", ""),
        "rationale": result.get("rationale", ""),
        "expected_learning": result.get("expected_learning", ""),
        "experiment_type": result.get("experiment_type"),
        "confidence": result.get("confidence", "medium"),
        "validated_request": result.get("validated_request"),
        "validation_errors": result.get("validation_errors") or [],
        "assistant_message": result.get("assistant_message", ""),
        "usage": usage,
        "started_at": started_at,
        "provider": result.get("provider") or "gemini",
        "model": result.get("model"),
        "tokens_used": int(
            usage.get("total_tokens")
            or result.get("tokens_used")
            or 0
        ),
        "input_data": result.get("input_data") or {
            "campaign_id": str(campaign_id),
            "previous_ledger_id": str(previous_ledger_id),
            "evidence_stages": [
                "development",
                "validation",
            ],
            "recommendation": {
                "research_question": research_question,
                "hypothesis": hypothesis,
                "single_change": single_change,
                "evidence_refs": list(recommendation["evidence_refs"]),
            },
        },
        "output_data": result.get("output_data") or {
            "status": status,
            "research_question": result.get("research_question", ""),
            "hypothesis": result.get("hypothesis", ""),
            "recommendation": {
                "research_question": research_question,
                "hypothesis": hypothesis,
                "single_change": single_change,
            },
        },
    }
