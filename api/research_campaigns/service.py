# -*- coding: utf-8 -*-
"""
Created on Mon Nov 30 00:28:37 2026

@author: mohak
"""


# api/research_campaigns/service.py

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from api.research.family import (
    resolve_hypothesis_family,
    research_request_hash,
)
from api.research.models import ResearchRequest


MAX_CAMPAIGN_EXPERIMENTS = 3
VALID_CAMPAIGN_MODES = {"auto", "semi_auto"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _rows(response: Any) -> list[dict]:
    return response.data or []


def _first_row(response: Any) -> dict:
    rows = _rows(response)
    if not rows:
        raise RuntimeError("Supabase returned no row for the campaign operation.")
    return rows[0]


def _next_family_trial_number(db: Any, family: str) -> int:
    """Return the next trial number within a hypothesis family."""

    response = (
        db.table("research_ledger")
        .select("trial_number")
        .eq("hypothesis_family", family)
        .order("trial_number", desc=True)
        .limit(1)
        .execute()
    )

    rows = _rows(response)
    if not rows or rows[0].get("trial_number") is None:
        return 1

    return int(rows[0]["trial_number"]) + 1


def get_campaign(db: Any, campaign_id: str | UUID) -> dict:
    """Return one campaign or raise LookupError."""

    response = (
        db.table("research_campaigns")
        .select("*")
        .eq("id", str(campaign_id))
        .limit(1)
        .execute()
    )

    rows = _rows(response)
    if not rows:
        raise LookupError(f"Campaign not found: {campaign_id}")

    return rows[0]


def get_campaign_for_initial_ledger(
    db: Any,
    initial_ledger_id: str | UUID,
) -> dict | None:
    """
    Find the campaign already created for an initial proposal.

    The initial ledger ID is stored in campaign metadata. This makes
    normal API retries idempotent without changing the existing
    proposal-persistence RPC signature.
    """

    response = (
        db.table("research_campaigns")
        .select("*")
        .contains(
            "metadata",
            {"initial_ledger_id": str(initial_ledger_id)},
        )
        .limit(1)
        .execute()
    )

    rows = _rows(response)
    return rows[0] if rows else None


def create_campaign_for_proposal(
    *,
    db: Any,
    session_id: str | UUID,
    ledger_id: str | UUID,
    run_id: str | UUID,
    mode: str,
    research_request_data: dict,
) -> dict:
    """Create or recover the campaign associated with an initial proposal."""

    normalized_mode = str(mode).strip().lower()

    if normalized_mode not in VALID_CAMPAIGN_MODES:
        raise ValueError(
            "Campaign mode must be either 'auto' or 'semi_auto'."
        )

    research_request = ResearchRequest.model_validate(
        research_request_data
    )
    family = resolve_hypothesis_family(research_request)
    request_hash = research_request_hash(research_request)

    # First recover an existing campaign. A previous attempt may have
    # inserted the campaign but failed while linking the ledger.
    campaign = get_campaign_for_initial_ledger(db, ledger_id)

    if campaign:
        if campaign.get("mode") != normalized_mode:
            raise ValueError(
                "A campaign already exists for this proposal with "
                "a different execution mode."
            )
    else:
        campaign = _first_row(
            db.table("research_campaigns")
            .insert({
                "session_id": str(session_id),
                "hypothesis_family": family,
                "mode": normalized_mode,
                "status": "awaiting_approval",
                "max_experiments": MAX_CAMPAIGN_EXPERIMENTS,
                "completed_experiments": 0,
                "current_iteration": 1,
                "experiment_ledger_ids": [str(ledger_id)],
                "current_ledger_id": str(ledger_id),
                "holdout_used": False,
                "next_action": "awaiting_initial_approval",
                "metadata": {
                    "initial_ledger_id": str(ledger_id),
                    "initial_run_id": str(run_id),
                    "created_by": "research_cockpit",
                    "schema_version": 1,
                },
                "created_at": _now(),
                "updated_at": _now(),
            })
            .execute()
        )

    # Allocate a family-wide trial number. Retry a unique-key collision
    # because another request may have claimed that number concurrently.
    updated = None

    for attempt in range(5):
        trial_number = _next_family_trial_number(db, family)

        try:
            updated = (
                db.table("research_ledger")
                .update({
                    "campaign_id": campaign["id"],
                    "trial_number": trial_number,
                    "hypothesis_family": family,
                    "research_request_hash": request_hash,
                    "updated_at": _now(),
                })
                .eq("id", str(ledger_id))
                .eq("session_id", str(session_id))
                .select("id")
                .execute()
            )
            break

        except Exception as exc:
            is_unique_conflict = (
                getattr(exc, "code", None) == "23505"
                or "23505" in str(exc)
                or "uq_research_ledger_family_trial" in str(exc)
            )

            if not is_unique_conflict or attempt == 4:
                raise

    if not _rows(updated):
        raise RuntimeError(
            "The campaign exists, but its initial ledger entry "
            "could not be linked. Retry after checking the ledger."
        )

    return campaign


def update_campaign(
    db: Any,
    campaign_id: str | UUID,
    *,
    values: dict,
    expected_status: str | None = None,
) -> dict:
    """
    Update campaign state, optionally using a status compare-and-set.

    When expected_status is supplied, the update only succeeds if the
    campaign still has that status.
    """

    payload = dict(values)
    payload["updated_at"] = _now()

    query = (
        db.table("research_campaigns")
        .update(payload)
        .eq("id", str(campaign_id))
    )

    if expected_status is not None:
        query = query.eq("status", expected_status)

    response = query.select("*").execute()
    rows = _rows(response)

    if not rows:
        raise RuntimeError(
            "Campaign update was not applied. It may have changed "
            "state concurrently or may not exist."
        )

    return rows[0]


def append_campaign_ledger(
    *,
    db: Any,
    campaign_id: str | UUID,
    ledger_id: str | UUID,
    trial_number: int,
    research_request_data: dict,
) -> dict:
    """
    Link a newly persisted proposal ledger entry to an existing campaign.

    The caller must enforce the campaign's mode, approval policy,
    status and three-experiment limit before calling this function.
    This function only performs the persistence/linking operation.
    """

    campaign = get_campaign(db, campaign_id)

    if campaign.get("status") in {
        "completed",
        "stopped",
        "failed",
    }:
        raise ValueError(
            f"Cannot append an experiment to a {campaign.get('status')} campaign."
        )

    if trial_number < 1 or trial_number > int(
        campaign.get("max_experiments") or MAX_CAMPAIGN_EXPERIMENTS
    ):
        raise ValueError("Trial number exceeds the campaign experiment limit.")

    existing_ids = [
        str(value)
        for value in (campaign.get("experiment_ledger_ids") or [])
    ]

    if str(ledger_id) in existing_ids:
        return campaign

    research_request = ResearchRequest.model_validate(
        research_request_data
    )

    family = resolve_hypothesis_family(research_request)
    request_hash = research_request_hash(research_request)

    if family != campaign.get("hypothesis_family"):
        raise ValueError(
            "The proposed experiment does not belong to the campaign's "
            "hypothesis family. Start a separate campaign instead."
        )

    existing_ids.append(str(ledger_id))

    updated_ledger = (
        db.table("research_ledger")
        .update({
            "campaign_id": str(campaign_id),
            "trial_number": _next_family_trial_number(db, family),
            "hypothesis_family": family,
            "research_request_hash": request_hash,
            "updated_at": _now(),
        })
        .eq("id", str(ledger_id))
        .eq("session_id", str(campaign["session_id"]))
        .select("id")
        .execute()
    )

    if not _rows(updated_ledger):
        raise RuntimeError(
            "Could not link the new proposal ledger entry to its campaign."
        )

    return update_campaign(
        db,
        campaign_id,
        values={
            "experiment_ledger_ids": existing_ids,
            "current_ledger_id": str(ledger_id),
            "current_iteration": trial_number,
            "status": "proposing_next",
            "next_action": "awaiting_approval",
        },
    )


def stop_campaign(
    db: Any,
    campaign_id: str | UUID,
    *,
    reason: str = "Stopped by user.",
) -> dict:
    """Stop a campaign from scheduling any further experiments."""

    campaign = get_campaign(db, campaign_id)

    if campaign.get("status") in {"completed", "stopped", "failed"}:
        return campaign

    return update_campaign(
        db,
        campaign_id,
        values={
            "status": "stopped",
            "next_action": "none",
            "stop_reason": reason[:1000],
        },
    )


def list_session_campaigns(
    db: Any,
    session_id: str | UUID,
    *,
    limit: int = 50,
) -> list[dict]:
    """List campaigns belonging to a research chat session."""

    safe_limit = max(1, min(int(limit), 100))

    response = (
        db.table("research_campaigns")
        .select("*")
        .eq("session_id", str(session_id))
        .order("created_at", desc=True)
        .limit(safe_limit)
        .execute()
    )

    return _rows(response)
