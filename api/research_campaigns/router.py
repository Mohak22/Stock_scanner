
from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Mon Nov 30 01:12:00 2026

@author: mohak
"""


"""API endpoints for persistent research campaigns."""


import logging
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.integrations.supabase_client import get_supabase_client
from api.research_campaigns.service import (
    get_campaign,
    list_session_campaigns,
    stop_campaign,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/sessions/{session_id}/campaigns",
    tags=["research-campaigns"],
)


class StopCampaignRequest(BaseModel):
    reason: str = Field(
        default="Stopped by user.",
        min_length=1,
        max_length=1000,
    )


def _db() -> Any:
    return get_supabase_client()


def _get_active_session(session_id: UUID) -> dict:
    response = (
        _db()
        .table("chat_sessions")
        .select("id,status")
        .eq("id", str(session_id))
        .limit(1)
        .execute()
    )

    rows = response.data or []

    if not rows:
        raise HTTPException(
            status_code=404,
            detail="Research chat session not found.",
        )

    if rows[0].get("status") != "active":
        raise HTTPException(
            status_code=409,
            detail="This research chat session is not active.",
        )

    return rows[0]


def _get_session_campaign(
    session_id: UUID,
    campaign_id: UUID,
) -> dict:
    _get_active_session(session_id)

    try:
        campaign = get_campaign(_db(), campaign_id)
    except LookupError as exc:
        raise HTTPException(
            status_code=404,
            detail="Research campaign not found.",
        ) from exc

    if str(campaign.get("session_id")) != str(session_id):
        # Do not reveal whether another session owns this campaign.
        raise HTTPException(
            status_code=404,
            detail="Research campaign not found.",
        )

    return campaign


def _get_campaign_ledger(campaign_id: UUID) -> list[dict]:
    response = (
        _db()
        .table("research_ledger")
        .select(
            "id,session_id,campaign_id,trial_number,"
            "hypothesis_family,research_request_hash,"
            "approval_status,status,agent_run_id,"
            "created_at,updated_at"
        )
        .eq("campaign_id", str(campaign_id))
        .order("trial_number")
        .execute()
    )

    return response.data or []


@router.get("")
def get_session_campaigns(session_id: UUID) -> dict:
    """List campaigns associated with one active research session."""

    _get_active_session(session_id)

    try:
        campaigns = list_session_campaigns(
            _db(),
            session_id,
            limit=100,
        )

        return {
            "success": True,
            "campaigns": campaigns,
            "count": len(campaigns),
        }

    except Exception as exc:
        logger.exception(
            "Could not list campaigns for session %s",
            session_id,
        )
        raise HTTPException(
            status_code=502,
            detail="Could not load research campaigns.",
        ) from exc


@router.get("/{campaign_id}")
def get_session_campaign(
    session_id: UUID,
    campaign_id: UUID,
) -> dict:
    """Get campaign state and its linked proposal/run ledger entries."""

    campaign = _get_session_campaign(
        session_id,
        campaign_id,
    )

    try:
        ledger = _get_campaign_ledger(campaign_id)

        return {
            "success": True,
            "campaign": campaign,
            "experiments": ledger,
            "experiment_count": len(ledger),
        }

    except Exception as exc:
        logger.exception(
            "Could not load campaign %s",
            campaign_id,
        )
        raise HTTPException(
            status_code=502,
            detail="Could not load campaign details.",
        ) from exc


@router.post("/{campaign_id}/stop")
def stop_session_campaign(
    session_id: UUID,
    campaign_id: UUID,
    request: StopCampaignRequest,
) -> dict:
    """Stop a campaign from scheduling any additional experiments."""

    _get_session_campaign(session_id, campaign_id)

    try:
        campaign = stop_campaign(
            _db(),
            campaign_id,
            reason=request.reason.strip(),
        )

        return {
            "success": True,
            "campaign": campaign,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception(
            "Could not stop campaign %s",
            campaign_id,
        )
        raise HTTPException(
            status_code=502,
            detail="Could not stop the research campaign.",
        ) from exc
