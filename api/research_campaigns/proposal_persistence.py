from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Mon Nov 30 01:16:12 2026

@author: mohak
"""
# -*- coding: utf-8 -*-
"""Persist a validated follow-up proposal within an existing campaign."""

from datetime import datetime, timezone
from uuid import NAMESPACE_URL, uuid5

from api.research.models import ResearchRequest
from api.research_agent.models import Agent2Proposal
from api.research_campaigns.guards import (
    CampaignIntegrityError,
    validate_campaign_capacity,
    validate_followup_protocol,
)
from api.research_campaigns.service import (
    append_campaign_ledger,
    get_campaign,
)
from api.research.family import resolve_hypothesis_family


class CampaignProposalPersistenceError(RuntimeError):
    """Raised when a campaign follow-up cannot be persisted safely."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _first_row(data):
    if isinstance(data, list) and data:
        return data[0]

    if isinstance(data, dict):
        if "ledger_id" in data or "agent_run_id" in data:
            return data

        for key in (
            "result",
            "data",
            "persist_langgraph_proposal_idempotent",
        ):
            nested = data.get(key)

            if isinstance(nested, list) and nested:
                return nested[0]

            if isinstance(nested, dict):
                return nested

    raise CampaignProposalPersistenceError(
        "Proposal persistence RPC returned an unexpected response."
    )


def _get_ledger(db, ledger_id: str) -> dict:
    response = (
        db.table("research_ledger")
        .select("*")
        .eq("id", str(ledger_id))
        .limit(1)
        .execute()
    )

    rows = response.data or []

    if not rows:
        raise CampaignProposalPersistenceError(
            f"Campaign ledger entry not found: {ledger_id}"
        )

    return rows[0]


def _parent_experiment_id(previous_ledger: dict):
    decision = previous_ledger.get("decision") or {}

    return (
        previous_ledger.get("github_experiment_id")
        or decision.get("experiment_id")
    )


def persist_campaign_followup_proposal(
    db,
    campaign_id: str,
    designer_result: dict,
) -> dict:
    """Persist a follow-up proposal without approving or executing it."""

    if designer_result.get("status") != "proposal_validated":
        raise CampaignProposalPersistenceError(
            "Only a validated Designer proposal can be persisted."
        )

    campaign = get_campaign(db, str(campaign_id))

    if campaign.get("status") in {
        "completed",
        "stopped",
        "failed",
    }:
        raise CampaignProposalPersistenceError(
            "Cannot add a proposal to a terminal campaign."
        )

    if campaign.get("status") not in {
        "analysing",
        "proposing_next",
        "paused",
    }:
        raise CampaignProposalPersistenceError(
            "Campaign is not ready for a follow-up proposal."
        )

    maximum = int(campaign.get("max_experiments", 3))
    completed = int(campaign.get("completed_experiments", 0))
    trial_number = completed + 1

    validate_campaign_capacity(
        completed_experiments=completed,
        max_experiments=maximum,
        next_trial_number=trial_number,
    )

    request_data = (
        designer_result.get("validated_request")
        or designer_result.get("research_request")
    )

    if not request_data:
        raise CampaignProposalPersistenceError(
            "Designer result is missing its validated research request."
        )

    research_request = ResearchRequest.model_validate(request_data)

    previous_ledger_id = campaign.get("current_ledger_id")

    if not previous_ledger_id:
        raise CampaignProposalPersistenceError(
            "Campaign has no current ledger entry for follow-up lineage."
        )

    previous_ledger = _get_ledger(db, str(previous_ledger_id))

    if previous_ledger.get("status") != "completed":
        raise CampaignProposalPersistenceError(
            "Follow-up design requires a completed parent experiment."
        )

    if previous_ledger.get("approval_status") != "approved":
        raise CampaignProposalPersistenceError(
            "The parent experiment was not approved."
        )

    previous_request_data = (
        (previous_ledger.get("proposal") or {}).get("research_request")
    )

    if not previous_request_data:
        raise CampaignProposalPersistenceError(
            "The parent ledger entry has no stored research request."
        )

    previous_request = ResearchRequest.model_validate(
        previous_request_data
    )

    validate_followup_protocol(
        original_request=previous_request,
        proposed_request=research_request,
    )

    family = resolve_hypothesis_family(research_request)

    if family != campaign.get("hypothesis_family"):
        raise CampaignIntegrityError(
            "The proposed experiment falls outside the campaign's "
            "original hypothesis family. Start a separate campaign."
        )

    required = (
        "research_question",
        "hypothesis",
        "rationale",
        "expected_learning",
        "experiment_type",
    )

    missing = [
        field
        for field in required
        if not designer_result.get(field)
    ]

    if missing:
        raise CampaignProposalPersistenceError(
            "Designer result is missing required proposal fields: "
            + ", ".join(missing)
        )

    proposal = Agent2Proposal(
        research_question=designer_result["research_question"],
        hypothesis=designer_result["hypothesis"],
        rationale=designer_result["rationale"],
        expected_learning=designer_result["expected_learning"],
        experiment_type=designer_result["experiment_type"],
        confidence=designer_result.get("confidence", "medium"),
        research_request=research_request,
        parent_experiment_id=_parent_experiment_id(previous_ledger),
    )

    proposal_data = proposal.model_dump(mode="json")

    client_message_id = (
        f"campaign-{campaign_id}-trial-{trial_number}"
    )

    run_id = str(
        uuid5(
            NAMESPACE_URL,
            f"stock-scanner:{campaign_id}:trial:{trial_number}",
        )
    )

    rpc_response = db.rpc(
        "persist_langgraph_proposal_idempotent",
        {
            "p_run_id": run_id,
            "p_session_id": str(campaign["session_id"]),
            "p_thread_id": str(campaign["session_id"]),
            "p_provider": designer_result.get("provider", "gemini"),
            "p_model": designer_result.get("model"),
            "p_tokens_used": int(
                designer_result.get("tokens_used") or 0
            ),
            "p_input_data": designer_result.get("input_data") or {},
            "p_output_data": designer_result.get("output_data") or {
                "proposal": proposal_data
            },
            "p_started_at": (
                designer_result.get("started_at") or _now()
            ),
            "p_hypothesis": proposal.hypothesis,
            "p_proposal": proposal_data,
            "p_client_message_id": client_message_id,
        },
    ).execute()

    persisted = _first_row(rpc_response.data)

    ledger_id = (
        persisted.get("ledger_id")
        or persisted.get("research_ledger_id")
    )

    persisted_run_id = (
        persisted.get("agent_run_id")
        or persisted.get("run_id")
        or run_id
    )

    if not ledger_id:
        raise CampaignProposalPersistenceError(
            "Persistence RPC did not return a ledger_id."
        )

    campaign_link = append_campaign_ledger(
        db=db,
        campaign_id=str(campaign_id),
        ledger_id=str(ledger_id),
        trial_number=trial_number,
        research_request_data=research_request.model_dump(
            mode="json"
        ),
    )

    return {
        "status": "awaiting_approval",
        "campaign_id": str(campaign_id),
        "trial_number": trial_number,
        "agent_run_id": str(persisted_run_id),
        "ledger_id": str(ledger_id),
        "proposal": proposal_data,
        "campaign_link": campaign_link,
    }