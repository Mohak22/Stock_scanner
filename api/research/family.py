# -*- coding: utf-8 -*-
"""
Created on Sun Nov 29 23:38:29 2026

@author: mohak
"""


from __future__ import annotations

import hashlib
import json
from typing import Any

from api.research.models import ResearchRequest


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _normalise_condition(condition: dict) -> dict:
    left = condition.get("left") or {}
    right = condition.get("right") or {}

    left_feature = {
        "feature": left.get("feature"),
        "parameters": left.get("parameters") or {},
        "multiplier": left.get("multiplier", 1.0),
    }

    if "value" in right:
        # Different numeric thresholds can belong to
        # the same underlying hypothesis family.
        right_feature = {
            "type": "numeric_threshold"
        }
    else:
        right_feature = {
            "feature": right.get("feature"),
            "parameters": right.get("parameters") or {},
            "multiplier": right.get("multiplier", 1.0),
        }

    return {
        "left": left_feature,
        "operator": condition.get("operator"),
        "right": right_feature,
    }


def build_hypothesis_family_payload(
    request: ResearchRequest,
) -> dict:
    request_data = request.model_dump(mode="json")

    conditions = [
        _normalise_condition(condition)
        for condition in request_data.get("entry_conditions", [])
    ]

    features = sorted(
        request_data.get("features", []),
        key=_canonical_json,
    )

    conditions = sorted(
        conditions,
        key=_canonical_json,
    )

    return {
        "family_schema_version": 1,
        "strategy": {
            "features": features,
            "entry_conditions": conditions,
        },
        "universe": request_data.get("universe"),
        "target_horizons": sorted(
            set(request_data.get("evaluation_horizons", []))
        ),
    }


def resolve_hypothesis_family(
    request: ResearchRequest,
) -> str:
    payload = build_hypothesis_family_payload(request)

    digest = hashlib.sha256(
        _canonical_json(payload).encode("utf-8")
    ).hexdigest()

    return f"hf_v1_{digest}"


def research_request_hash(
    request: ResearchRequest,
) -> str:
    payload = request.model_dump(mode="json")

    return hashlib.sha256(
        _canonical_json(payload).encode("utf-8")
    ).hexdigest()
