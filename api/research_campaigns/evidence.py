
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
MAX_RECOMMENDATION_EVIDENCE_REFS = 8


def _collect_scalar_values(
    value: Any,
    prefix: str = "",
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Collect exact dotted paths to scalar evidence values."""

    if result is None:
        result = {}

    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            child_path = (
                f"{prefix}.{key_text}"
                if prefix
                else key_text
            )
            _collect_scalar_values(child, child_path, result)

    elif isinstance(value, list):
        for index, child in enumerate(value):
            _collect_scalar_values(
                child,
                f"{prefix}.{index}",
                result,
            )

    elif prefix:
        result[prefix] = value

    return result


def validate_recommendation_evidence_refs(
    evidence_summary: dict[str, Any] | None,
    evidence_refs: Any,
) -> None:
    """Verify references resolve to real development/validation values."""

    if not isinstance(evidence_summary, dict):
        raise ValueError(
            "A completed experiment evidence summary is required."
        )

    stages = evidence_summary.get("stages")

    if not isinstance(stages, dict):
        raise ValueError(
            "Evidence summary does not contain a valid stages object."
        )

    if not isinstance(evidence_refs, list) or not evidence_refs:
        raise ValueError(
            "A follow-up recommendation requires evidence references."
        )

    if len(evidence_refs) > MAX_RECOMMENDATION_EVIDENCE_REFS:
        raise ValueError(
            "A follow-up recommendation may contain at most "
            f"{MAX_RECOMMENDATION_EVIDENCE_REFS} evidence references."
        )

    if any(
        not isinstance(path, str) or not path.strip()
        for path in evidence_refs
    ):
        raise ValueError(
            "Evidence references must be non-empty strings."
        )

    if len(set(evidence_refs)) != len(evidence_refs):
        raise ValueError(
            "Evidence references must not contain duplicates."
        )

    allowed_prefixes = (
        "stages.development.",
        "stages.validation.",
    )

    if any(
        not path.startswith(allowed_prefixes)
        for path in evidence_refs
    ):
        raise ValueError(
            "Follow-up recommendations may reference development "
            "and validation evidence only."
        )

    if not any(
        path.startswith("stages.validation.")
        for path in evidence_refs
    ):
        raise ValueError(
            "A follow-up recommendation requires at least one "
            "validation evidence reference."
        )

    available_values: dict[str, Any] = {}

    for stage_name in ITERATIVE_STAGES:
        stage_data = stages.get(stage_name)

        if stage_data is None:
            continue

        if not isinstance(stage_data, dict):
            raise ValueError(
                f"Evidence stage '{stage_name}' has an invalid format."
            )

        _collect_scalar_values(
            stage_data,
            f"stages.{stage_name}",
            available_values,
        )

    for path in evidence_refs:
        if path not in available_values:
            raise ValueError(
                f"Unsupported or unresolved evidence reference: {path!r}."
            )

        if available_values[path] is None:
            raise ValueError(
                f"Evidence reference resolves to a null value: {path!r}."
            )


def development_validation_evidence(
    evidence_summary: dict[str, Any] | None,
) -> dict[str, Any]:
    """Return only development and validation evidence."""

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
