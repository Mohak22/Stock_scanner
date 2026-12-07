
from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Mon Nov 30 01:18:01 2026

@author: mohak
"""


"""Deterministic integrity checks for research campaign follow-ups."""


from typing import Any

from api.research.models import ResearchRequest


# These fields define the evaluation protocol. A follow-up may test a
# different threshold or feature within its hypothesis family, but it
# must not move the evaluation periods or alter how outcomes are measured.
PROTECTED_PROTOCOL_FIELDS = (
    "development_start",
    "development_end",
    "validation_start",
    "validation_end",
    "holdout_start",
    "holdout_end",
    "temporal_convention",
    "signal_timing",
    "execution_timing",
    "outcome_definition",
    "price_field",
)


class CampaignIntegrityError(ValueError):
    """Raised when a follow-up violates campaign protocol."""


def _dump_request(request: ResearchRequest | dict[str, Any]) -> dict[str, Any]:
    if isinstance(request, ResearchRequest):
        return request.model_dump(mode="json", exclude_unset=False)
    return ResearchRequest.model_validate(request).model_dump(
        mode="json",
        exclude_unset=False,
    )


def validate_followup_protocol(
    original_request: ResearchRequest | dict[str, Any],
    proposed_request: ResearchRequest | dict[str, Any],
) -> None:
    """
    Ensure a follow-up preserves the original evaluation protocol.

    Strategy parameters may change only where the campaign's other
    deterministic guardrails permit them. Evaluation windows and
    outcome semantics are immutable within a campaign.
    """
    original = _dump_request(original_request)
    proposed = _dump_request(proposed_request)

    changed = []

    for field in PROTECTED_PROTOCOL_FIELDS:
        if field not in original and field not in proposed:
            continue

        if original.get(field) != proposed.get(field):
            changed.append(field)

    if changed:
        fields = ", ".join(changed)
        raise CampaignIntegrityError(
            "Follow-up changed protected research protocol field(s): "
            f"{fields}. Start a separate campaign to change the evaluation "
            "protocol."
        )


def validate_campaign_capacity(
    *,
    completed_experiments: int,
    max_experiments: int,
    next_trial_number: int,
) -> None:
    """Enforce the hard campaign limit independently of LLM output."""
    if not 1 <= max_experiments <= 3:
        raise CampaignIntegrityError(
            "Campaign max_experiments must be between 1 and 3."
        )

    if completed_experiments < 0:
        raise CampaignIntegrityError(
            "completed_experiments cannot be negative."
        )

    if completed_experiments >= max_experiments:
        raise CampaignIntegrityError(
            "Campaign has reached its experiment limit."
        )

    if next_trial_number != completed_experiments + 1:
        raise CampaignIntegrityError(
            "Next trial number does not match the campaign completion count."
        )

    if next_trial_number > max_experiments:
        raise CampaignIntegrityError(
            "Next trial would exceed the campaign experiment limit."
        )
