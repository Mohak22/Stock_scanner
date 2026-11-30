
from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Mon Nov 30 01:14:20 2026

@author: mohak
"""


"""Evidence preparation and holdout protection for research campaigns."""


from copy import deepcopy
from typing import Any


ITERATIVE_STAGES = ("development", "validation")


def development_validation_evidence(
    evidence_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Return only development and validation evidence.

    The final holdout is deliberately excluded from iterative
    follow-up design, even if it exists in the stored ledger record.
    """

    if not isinstance(evidence_summary, dict):
        raise ValueError("Completed experiment evidence is required.")

    stages = evidence_summary.get("stages")

    if not isinstance(stages, dict):
        raise ValueError(
            "Evidence summary does not contain a valid stages object."
        )

    safe_stages: dict[str, Any] = {}

    for stage_name in ITERATIVE_STAGES:
        stage_data = stages.get(stage_name)

        if stage_data is None:
            safe_stages[stage_name] = None
        elif isinstance(stage_data, dict):
            safe_stages[stage_name] = deepcopy(stage_data)
        else:
            raise ValueError(
                f"Evidence stage '{stage_name}' has an invalid format."
            )

    if not any(safe_stages.get(name) for name in ITERATIVE_STAGES):
        raise ValueError(
            "No development or validation evidence is available "
            "for follow-up design."
        )

    # Explicitly reconstruct the output. Do not copy unknown top-level
    # fields that could contain final-holdout data.
    safe_result = {
        "research_config": {},
        "stages": safe_stages,
    }

    research_config = evidence_summary.get("research_config")

    if isinstance(research_config, dict):
        allowed_config_fields = {
            "research_question",
            "hypothesis",
            "development_start",
            "development_end",
            "validation_start",
            "validation_end",
            "evaluation_horizons",
            "temporal_convention",
        }

        safe_result["research_config"] = {
            key: deepcopy(value)
            for key, value in research_config.items()
            if key in allowed_config_fields
        }

    # The final_holdout key is intentionally not present.
    return safe_result


def has_validation_evidence(
    evidence_summary: dict[str, Any] | None,
) -> bool:
    """Check whether non-empty validation evidence is stored."""

    if not isinstance(evidence_summary, dict):
        return False

    stages = evidence_summary.get("stages")

    if not isinstance(stages, dict):
        return False

    validation = stages.get("validation")

    return isinstance(validation, dict) and bool(validation)
