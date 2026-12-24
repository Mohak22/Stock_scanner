# -*- coding: utf-8 -*-
"""
Created on Thu Dec 24 12:27:31 2026

@author: mohak
"""


from __future__ import annotations

"""
Deterministic, evidence-driven next-experiment recommendations.

The Python research engine is the source of truth.
Recommendations are derived exclusively from development and validation
net-performance evidence.

The LLM does not select the next research direction.
"""

import math
from typing import Any

from api.research.features import get_feature_column_candidates


MIN_VALID_OBSERVATIONS = 30


# Only fixed buckets whose boundaries have the same meaning across
# development and validation are eligible for automatic recommendations.
#
# Stage-specific quartile buckets are deliberately excluded because
# their boundaries can differ between stages.

FIXED_FEATURE_BUCKETS = {
    "RSI_9": {
        "feature_id": "rsi",
        "display_name": "Stock RSI(9)",
        "buckets": {
            "BELOW_30": {
                "description": "RSI(9) below 30",
                "condition": "RSI(9) < 30",
            },
            "30_TO_40": {
                "description": "RSI(9) between 30 and 40",
                "condition": "RSI(9) >= 30 and RSI(9) < 40",
            },
            "40_TO_50": {
                "description": "RSI(9) between 40 and 50",
                "condition": "RSI(9) >= 40 and RSI(9) < 50",
            },
            "50_TO_60": {
                "description": "RSI(9) between 50 and 60",
                "condition": "RSI(9) >= 50 and RSI(9) < 60",
            },
            "60_TO_70": {
                "description": "RSI(9) between 60 and 70",
                "condition": "RSI(9) >= 60 and RSI(9) <= 70",
            },
            "ABOVE_70": {
                "description": "RSI(9) above 70",
                "condition": "RSI(9) > 70",
            },
        },
    },

    "RELATIVE_VOLUME_20": {
        "feature_id": "relative_volume",
        "display_name": "Relative Volume(20)",
        "buckets": {
            "BELOW_0.9": {
                "description": "Relative volume below 0.9",
                "condition": "Relative Volume(20) < 0.9",
            },
            "0.9_TO_1.5": {
                "description": "Relative volume between 0.9 and 1.5",
                "condition": (
                    "Relative Volume(20) >= 0.9 "
                    "and Relative Volume(20) < 1.5"
                ),
            },
            "1.5_TO_2.0": {
                "description": "Relative volume between 1.5 and 2.0",
                "condition": (
                    "Relative Volume(20) >= 1.5 "
                    "and Relative Volume(20) <= 2.0"
                ),
            },
            "ABOVE_2.0": {
                "description": "Relative volume above 2.0",
                "condition": "Relative Volume(20) > 2.0",
            },
        },
    },

    "DELIVERY_PERCENTAGE_RATIO_5": {
        "feature_id": "delivery_percentage_vs_average",
        "display_name": "Delivery percentage ratio(5)",
        "buckets": {
            "BELOW_AVERAGE": {
                "description": "Delivery percentage below its prior average",
                "condition": (
                    "Delivery percentage ratio(5) < 1.0"
                ),
            },
            "ABOVE_AVERAGE": {
                "description": "Delivery percentage above its prior average",
                "condition": (
                    "Delivery percentage ratio(5) > 1.0"
                ),
            },
        },
    },
}


def _as_dict(value: Any) -> dict:
    if isinstance(value, dict):
        return value

    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")

    return {}


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None

    try:
        result = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(result):
        return None

    return result


def _count(value: Any) -> int:
    number = _number(value)

    if number is None or number < 0:
        return 0

    return int(number)


def _format_pp(value: float) -> str:
    return f"{value:+.2f} pp"


def _collect_more_evidence(
    title: str,
    rationale: str,
) -> dict:
    return {
        "action": "collect_more_evidence",
        "title": title,
        "rationale": rationale,
        "evidence_refs": [],
        "research_question": None,
        "hypothesis": None,
        "single_change": None,
    }


def _no_recommendation(
    title: str,
    rationale: str,
) -> dict:
    return {
        "action": "no_recommendation",
        "title": title,
        "rationale": rationale,
        "evidence_refs": [],
        "research_question": None,
        "hypothesis": None,
        "single_change": None,
    }


def _requested_feature_columns(
    research_request: dict,
) -> list[str]:
    """
    Return eligible fixed-bucket features explicitly present
    in the original ResearchRequest.

    Automatically injected context dimensions and unrequested
    features are not eligible for follow-up selection.
    """

    result = []
    seen = set()

    for feature in research_request.get("features") or []:

        if not isinstance(feature, dict):
            continue

        feature_id = feature.get("type")

        if not feature_id:
            continue

        parameters = feature.get("parameters") or {}

        try:
            candidates = get_feature_column_candidates(
                feature_id,
                parameters,
            )
        except Exception:
            continue

        for column in candidates:

            if (
                column in FIXED_FEATURE_BUCKETS
                and column not in seen
            ):
                result.append(column)
                seen.add(column)
                break

    return result


def _get_stage_baseline(
    stage: dict,
    horizon_key: str,
) -> dict | None:

    random_baseline = stage.get("random_baseline") or {}
    by_horizon = random_baseline.get("by_horizon") or {}

    baseline = by_horizon.get(horizon_key)

    return baseline if isinstance(baseline, dict) else None


def _get_bucket_metrics(
    stage: dict,
    column: str,
    bucket_label: str,
    horizon_key: str,
) -> tuple[dict | None, bool]:
    """
    Return net-performance metrics for one fixed feature bucket.

    Second return value indicates whether relevant evidence was
    found but failed the minimum sample-size requirement.
    """

    analysis = stage.get("analysis") or {}
    by_feature = analysis.get("by_feature") or {}

    feature_data = by_feature.get(column)

    if not isinstance(feature_data, dict):
        return None, False

    buckets = feature_data.get("buckets") or {}
    bucket = buckets.get(bucket_label)

    if not isinstance(bucket, dict):
        return None, False

    net_performance = bucket.get("net_performance") or {}
    metrics = net_performance.get(horizon_key)

    if not isinstance(metrics, dict):
        return None, False

    observations = _count(metrics.get("observations"))

    sample_quality = bucket.get("sample_quality")

    if (
        observations < MIN_VALID_OBSERVATIONS
        or sample_quality != "ADEQUATE"
    ):
        return None, True

    baseline = _get_stage_baseline(
        stage,
        horizon_key,
    )

    if baseline is None:
        return None, False

    baseline_observations = _count(
        baseline.get("observations")
    )

    if baseline_observations < MIN_VALID_OBSERVATIONS:
        return None, True

    average_net_return = _number(
        metrics.get("average_return")
    )

    average_net_excess = _number(
        metrics.get("average_excess_return")
    )

    full_strategy_net_excess = _number(
        baseline.get(
            "observed_mean_net_excess_return_pct"
        )
    )

    if any(value is None for value in (
        average_net_return,
        average_net_excess,
        full_strategy_net_excess,
    )):
        return None, False

    return {
        "observations": observations,
        "average_net_return": average_net_return,
        "average_net_excess": average_net_excess,
        "full_strategy_net_excess": full_strategy_net_excess,
    }, False


def _passes_stage_comparison(metrics: dict) -> bool:
    """
    A candidate must exhibit positive net return and positive
    net market-relative return, while exceeding the full strategy.
    """

    return (
        metrics["average_net_return"] > 0
        and metrics["average_net_excess"] > 0
        and (
            metrics["average_net_excess"]
            > metrics["full_strategy_net_excess"]
        )
    )


def _evidence_path(
    stage_name: str,
    column: str,
    bucket_label: str,
    horizon_key: str,
    metric: str,
) -> str:

    return (
        f"stages.{stage_name}.analysis.by_feature."
        f"{column}.buckets.{bucket_label}."
        f"net_performance.{horizon_key}.{metric}"
    )


def _baseline_path(
    stage_name: str,
    horizon_key: str,
) -> str:

    return (
        f"stages.{stage_name}.random_baseline."
        f"by_horizon.{horizon_key}."
        "observed_mean_net_excess_return_pct"
    )


def build_evidence_driven_recommendation(
    evidence: dict,
    research_request: dict | Any,
    *,
    interpretation_status: str | None = None,
) -> dict:
    """
    Construct the next-step recommendation using deterministic rules.

    A follow-up is recommended only when one requested, fixed feature
    bucket shows adequate positive net performance in both development
    and validation, relative to the full strategy, across multiple
    evaluation horizons.

    No final-holdout evidence is read by this function.
    """

    evidence = _as_dict(evidence)
    request = _as_dict(research_request)

    if interpretation_status == "insufficient_evidence":
        return _collect_more_evidence(
            "More evidence is required",
            (
                "The structured interpretation marked the available "
                "evidence insufficient. Obtain adequate development and "
                "validation evidence before designing another experiment."
            ),
        )

    stages = evidence.get("stages") or {}

    development = stages.get("development")
    validation = stages.get("validation")

    if not isinstance(development, dict) or not development:
        return _collect_more_evidence(
            "Development evidence is unavailable",
            "A follow-up cannot be justified without completed development evidence.",
        )

    if not isinstance(validation, dict) or not validation:
        return _collect_more_evidence(
            "Validation evidence is required",
            (
                "The validation stage is missing. Complete an independent "
                "validation evaluation before selecting a next experiment."
            ),
        )

    configured_horizons = []

    for value in request.get("evaluation_horizons") or []:
        try:
            horizon = int(value)
        except (TypeError, ValueError):
            continue

        if horizon > 0 and horizon not in configured_horizons:
            configured_horizons.append(horizon)

    configured_horizons.sort()

    if not configured_horizons:
        return _no_recommendation(
            "No evaluation horizons are available",
            (
                "The original ResearchRequest does not contain valid "
                "evaluation horizons. No follow-up direction can be "
                "selected from the available configuration."
            ),
        )

    required_horizons = (
        1
        if len(configured_horizons) == 1
        else max(2, math.ceil(len(configured_horizons) / 2))
    )

    # Only horizons with sufficient full-strategy observations
    # in BOTH development and validation may be considered.

    supported_horizons = []

    for horizon in configured_horizons:

        horizon_key = f"T+{horizon}"

        dev_baseline = _get_stage_baseline(
            development,
            horizon_key,
        )

        val_baseline = _get_stage_baseline(
            validation,
            horizon_key,
        )

        if not dev_baseline or not val_baseline:
            continue

        dev_observations = _count(
            dev_baseline.get("observations")
        )

        val_observations = _count(
            val_baseline.get("observations")
        )

        dev_excess = _number(
            dev_baseline.get(
                "observed_mean_net_excess_return_pct"
            )
        )

        val_excess = _number(
            val_baseline.get(
                "observed_mean_net_excess_return_pct"
            )
        )

        if (
            dev_observations >= MIN_VALID_OBSERVATIONS
            and val_observations >= MIN_VALID_OBSERVATIONS
            and dev_excess is not None
            and val_excess is not None
        ):
            supported_horizons.append(horizon)

    if len(supported_horizons) < required_horizons:
        return _collect_more_evidence(
            "Insufficient development/validation coverage",
            (
                f"Only {len(supported_horizons)} of "
                f"{len(configured_horizons)} configured horizons have "
                f"at least {MIN_VALID_OBSERVATIONS} valid net outcomes "
                "in both development and validation. More evidence is "
                "required before recommending a feature restriction."
            ),
        )

    eligible_columns = _requested_feature_columns(request)

    if not eligible_columns:
        return _no_recommendation(
            "No eligible feature dimension",
            (
                "None of the features explicitly included in the original "
                "ResearchRequest has a supported, consistently defined "
                "fixed-bucket analysis. No evidence-driven feature filter "
                "can be proposed automatically."
            ),
        )

    candidates = []
    low_sample_seen = False

    # Search only dimensions explicitly requested by the user.
    # Never select automatically injected or unrelated features.

    for column in eligible_columns:

        feature_spec = FIXED_FEATURE_BUCKETS[column]

        for bucket_label, bucket_spec in (
            feature_spec["buckets"].items()
        ):

            qualifying_horizons = []
            stage_metrics_by_horizon = {}

            for horizon in supported_horizons:

                horizon_key = f"T+{horizon}"

                dev_metrics, dev_low_sample = _get_bucket_metrics(
                    development,
                    column,
                    bucket_label,
                    horizon_key,
                )

                val_metrics, val_low_sample = _get_bucket_metrics(
                    validation,
                    column,
                    bucket_label,
                    horizon_key,
                )

                low_sample_seen = (
                    low_sample_seen
                    or dev_low_sample
                    or val_low_sample
                )

                if dev_metrics is None or val_metrics is None:
                    continue

                if (
                    _passes_stage_comparison(dev_metrics)
                    and _passes_stage_comparison(val_metrics)
                ):
                    qualifying_horizons.append(horizon)

                    stage_metrics_by_horizon[horizon] = {
                        "development": dev_metrics,
                        "validation": val_metrics,
                    }

            if len(qualifying_horizons) >= required_horizons:
                candidates.append({
                    "column": column,
                    "bucket_label": bucket_label,
                    "feature_spec": feature_spec,
                    "bucket_spec": bucket_spec,
                    "qualifying_horizons": qualifying_horizons,
                    "stage_metrics": stage_metrics_by_horizon,
                })

    if len(candidates) > 1:
        return _collect_more_evidence(
            "Multiple research dimensions remain plausible",
            (
                f"{len(candidates)} different feature buckets satisfy "
                "the development/validation comparison. Automatically "
                "choosing the strongest historical subgroup would introduce "
                "post-hoc selection bias. Do not select one automatically; "
                "pre-register a single candidate or obtain independent "
                "evidence before continuing."
            ),
        )

    if not candidates:
        if low_sample_seen:
            return _collect_more_evidence(
                "Feature-bucket samples are insufficient",
                (
                    f"At least one requested feature bucket has fewer "
                    f"than {MIN_VALID_OBSERVATIONS} valid net outcomes "
                    "in one or both stages. Do not use a low-sample "
                    "subgroup to justify a follow-up."
                ),
            )

        return _no_recommendation(
            "No evidence-supported follow-up was identified",
            (
                "No requested fixed feature bucket showed positive "
                "average net return and positive net excess return in "
                "both development and validation while exceeding the "
                "full-strategy average. The available evidence does not "
                "justify an automatic feature-filter experiment."
            ),
        )

    candidate = candidates[0]

    column = candidate["column"]
    bucket_label = candidate["bucket_label"]
    feature_spec = candidate["feature_spec"]
    bucket_spec = candidate["bucket_spec"]
    qualifying_horizons = candidate["qualifying_horizons"]

    # The first configured qualifying horizon is used for the
    # detailed rationale. Additional qualifying horizons are cited
    # to establish cross-horizon persistence.

    primary_horizon = qualifying_horizons[0]
    primary_key = f"T+{primary_horizon}"

    primary_metrics = candidate["stage_metrics"][primary_horizon]

    dev = primary_metrics["development"]
    val = primary_metrics["validation"]

    feature_name = feature_spec["display_name"]
    bucket_description = bucket_spec["description"]
    condition = bucket_spec["condition"]

    rationale = (
        f"Deterministic evidence rule: {bucket_description} showed "
        f"average net excess return of "
        f"{_format_pp(dev['average_net_excess'])} versus the "
        f"full-strategy average of "
        f"{_format_pp(dev['full_strategy_net_excess'])} "
        f"in development (n={dev['observations']}), and "
        f"{_format_pp(val['average_net_excess'])} versus "
        f"{_format_pp(val['full_strategy_net_excess'])} "
        f"in validation (n={val['observations']}) at {primary_key}. "
        f"The same checks passed in {len(qualifying_horizons)} "
        f"of {len(supported_horizons)} eligible horizons. "
        "These are descriptive subgroup averages, not statistical "
        "significance, independent confirmation or proof of profitability."
    )

    evidence_refs = [
        _evidence_path(
            "development",
            column,
            bucket_label,
            primary_key,
            "average_excess_return",
        ),
        _evidence_path(
            "development",
            column,
            bucket_label,
            primary_key,
            "observations",
        ),
        _baseline_path(
            "development",
            primary_key,
        ),
        _evidence_path(
            "validation",
            column,
            bucket_label,
            primary_key,
            "average_excess_return",
        ),
        _evidence_path(
            "validation",
            column,
            bucket_label,
            primary_key,
            "observations",
        ),
        _baseline_path(
            "validation",
            primary_key,
        ),
    ]

    if len(qualifying_horizons) > 1:
        secondary_horizon = qualifying_horizons[1]
        secondary_key = f"T+{secondary_horizon}"

        evidence_refs.extend([
            _evidence_path(
                "development",
                column,
                bucket_label,
                secondary_key,
                "average_excess_return",
            ),
            _evidence_path(
                "validation",
                column,
                bucket_label,
                secondary_key,
                "average_excess_return",
            ),
        ])

    return {
        "action": "follow_up_experiment",
        "title": f"Test {feature_name} bucket as a confirmation filter",
        "rationale": rationale,
        "evidence_refs": evidence_refs,
        "research_question": (
            f"Does restricting the existing signals to "
            f"{bucket_description} improve average net excess "
            "performance compared with the full signal set "
            "under the unchanged research protocol?"
        ),
        "hypothesis": (
            f"Signals satisfying {condition} will retain positive "
            "average net returns and higher average net excess "
            "returns than the full signal set when evaluated "
            "under the unchanged research protocol."
        ),
        "single_change": (
            f"Add one restriction to the existing entry conditions: "
            f"{condition}. Preserve every other condition, feature, "
            "universe, date range, horizon and timing setting."
        ),
    }
