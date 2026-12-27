# -*- coding: utf-8 -*-
"""
Created on Thu Dec 24 11:47:37 2026

@author: mohak
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

class EvidenceFinding(BaseModel):
    stage: Literal[
        "development",
        "validation",
        "final_holdout",
        "cross_stage",
    ]

    category: Literal[
        "performance",
        "validation",
        "cost",
        "baseline",
        "feature_bucket",
        "market_regime",
        "sample_quality",
        "concentration",
        "data_quality",
        "other",
    ]

    title: str = Field(min_length=3, max_length=140)
    explanation: str = Field(min_length=1, max_length=700)
    evidence_refs: list[str] = Field(
        min_length=1,
        max_length=8,
    )

class ValidationAssessment(BaseModel):
    status: Literal[
        "consistent",
        "deteriorated",
        "improved",
        "mixed",
        "not_available",
        "insufficient",
    ]

    explanation: str = Field(min_length=1, max_length=700)
    evidence_refs: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def validate_evidence(self):
        if (
            self.status not in {"not_available", "insufficient"}
            and not self.evidence_refs
        ):
            raise ValueError(
                "A validation assessment requires evidence references."
            )

        return self

class EvidenceLimitation(BaseModel):
    category: Literal[
        "sample_size",
        "costs",
        "baseline",
        "multiple_testing",
        "survivorship",
        "temporal_dependence",
        "missing_stage",
        "data_quality",
        "other",
    ]

    description: str = Field(min_length=1, max_length=500)
    evidence_refs: list[str] = Field(default_factory=list, max_length=6)

class NextStepRecommendation(BaseModel):
    action: Literal[
        "follow_up_experiment",
        "collect_more_evidence",
        "stop_research",
        "no_recommendation",
    ]

    title: str = Field(min_length=3, max_length=140)
    rationale: str = Field(min_length=1, max_length=700)

    evidence_refs: list[str] = Field(default_factory=list, max_length=8)

    research_question: str | None = Field(default=None, max_length=500)
    hypothesis: str | None = Field(default=None, max_length=500)
    single_change: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def validate_recommendation(self):
        if self.action == "follow_up_experiment":
            missing = [
                field
                for field in (
                    "research_question",
                    "hypothesis",
                    "single_change",
                )
                if not getattr(self, field)
            ]

            if missing:
                raise ValueError(
                    "A follow-up experiment requires: "
                    + ", ".join(missing)
                )

            if not self.evidence_refs:
                raise ValueError(
                    "A follow-up recommendation requires evidence references."
                )

        elif any((
            self.research_question,
            self.hypothesis,
            self.single_change,
        )):
            raise ValueError(
                "Only a follow-up experiment may contain a proposed "
                "research question, hypothesis or single change."
            )

        return self

class ResearchInterpretation(BaseModel):
    """
    Structured, evidence-grounded interpretation of one completed
    deterministic research run.
    """

    schema_version: Literal["1.0"] = "1.0"

    status: Literal[
        "complete",
        "insufficient_evidence",
    ]

    research_question: str = Field(min_length=1, max_length=700)
    hypothesis: str = Field(min_length=1, max_length=700)

    overall_assessment: Literal[
        "potential_signal",
        "mixed_evidence",
        "weak_evidence",
        "inconclusive",
        "not_assessed",
    ]

    executive_summary: str = Field(min_length=1, max_length=1000)

    findings: list[EvidenceFinding] = Field(
        default_factory=list,
        max_length=6,
    )

    validation_assessment: ValidationAssessment

    limitations: list[EvidenceLimitation] = Field(
        default_factory=list,
        max_length=8,
    )

    next_step: NextStepRecommendation


    @model_validator(mode="before")
    @classmethod
    def normalize_insufficient_evidence_assessment(cls, data):
        """
        Enforce the interpretation schema deterministically.

        If the LLM identifies insufficient evidence, the overall
        assessment must be not_assessed, regardless of what the
        LLM supplies in that field.
        """

        if not isinstance(data, dict):
            return data

        if data.get("status") == "insufficient_evidence":
            data = dict(data)
            data["overall_assessment"] = "not_assessed"

        return data

    @model_validator(mode="after")
    def validate_interpretation(self):
        if (
            self.status == "insufficient_evidence"
            and self.overall_assessment != "not_assessed"
        ):
            raise ValueError(
                "Insufficient evidence must use not_assessed."
            )

        if (
            self.status == "insufficient_evidence"
            and self.next_step.action
            not in {"collect_more_evidence", "no_recommendation"}
        ):
            raise ValueError(
                "Insufficient evidence cannot justify a follow-up "
                "experiment or a stop decision."
            )

        return self


def collect_evidence_reference_paths(
    evidence: dict,
    *,
    maximum: int | None = None,
) -> list[str]:
    """
    Collect paths to scalar values in the supplied evidence.

    By default, include every scalar path. The compact evidence
    has already been bounded by _compact_evidence(), so an
    arbitrary 600-path limit can incorrectly exclude valid metrics.

    An explicit maximum is still supported when required.
    """

    paths: list[str] = []

    def at_limit() -> bool:
        return maximum is not None and len(paths) >= maximum

    def walk(value, prefix: str = "") -> None:
        if at_limit():
            return

        if isinstance(value, dict):
            for key, child in value.items():
                if at_limit():
                    break

                key_text = str(key)
                child_path = (
                    f"{prefix}.{key_text}"
                    if prefix
                    else key_text
                )
                walk(child, child_path)

        elif isinstance(value, list):
            for index, child in enumerate(value):
                if at_limit():
                    break

                walk(child, f"{prefix}.{index}")

        elif prefix:
            paths.append(prefix)

    walk(evidence)

    return paths


def validate_interpretation_references(
    interpretation: ResearchInterpretation,
    evidence: dict,
) -> None:
    """
    Reject evidence references that do not resolve to supplied scalar
    values.

    Stage-local references in findings are accepted only when they
    resolve to an actual scalar under the finding's declared stage.
    They are converted to fully-qualified canonical paths.

    Follow-up recommendations may reference development and validation
    only, never final holdout.
    """

    valid_paths = set(
        collect_evidence_reference_paths(evidence)
    )

    def validate_paths(
        paths: list[str],
        *,
        label: str,
    ) -> None:
        for path in paths:
            if path not in valid_paths:
                raise ValueError(
                    f"{label} contains an unsupported evidence reference: "
                    f"{path!r}."
                )

    # --------------------------------------------------
    # FINDINGS
    # --------------------------------------------------

    for finding in interpretation.findings:

        if finding.stage != "cross_stage":
            stage_prefix = f"stages.{finding.stage}."
            canonical_refs = []

            for path in finding.evidence_refs:

                # Already fully qualified.
                if path in valid_paths:
                    canonical_refs.append(path)
                    continue

                # Try resolving a stage-relative reference.
                candidate = f"{stage_prefix}{path}"

                if candidate in valid_paths:
                    canonical_refs.append(candidate)
                else:
                    canonical_refs.append(path)

            # Persist canonical references in the interpretation.
            finding.evidence_refs = canonical_refs

        validate_paths(
            finding.evidence_refs,
            label="Finding",
        )

        if finding.stage != "cross_stage":
            expected_prefix = f"stages.{finding.stage}."

            if any(
                not path.startswith(expected_prefix)
                for path in finding.evidence_refs
            ):
                raise ValueError(
                    f"Finding stage {finding.stage!r} does not match "
                    "its evidence references."
                )

    # --------------------------------------------------
    # VALIDATION ASSESSMENT
    # --------------------------------------------------

    validate_paths(
        interpretation.validation_assessment.evidence_refs,
        label="Validation assessment",
    )

    if any(
        path.startswith("stages.final_holdout.")
        for path in interpretation.validation_assessment.evidence_refs
    ):
        raise ValueError(
            "Validation assessment cannot use final-holdout evidence."
        )

    # --------------------------------------------------
    # LIMITATIONS
    # --------------------------------------------------

    for limitation in interpretation.limitations:
        validate_paths(
            limitation.evidence_refs,
            label="Limitation",
        )

    # --------------------------------------------------
    # NEXT-STEP GOVERNANCE
    # --------------------------------------------------

    next_step = interpretation.next_step

    if next_step.action == "follow_up_experiment":

        allowed_prefixes = (
            "stages.development.",
            "stages.validation.",
        )

        if any(
            not path.startswith(allowed_prefixes)
            for path in next_step.evidence_refs
        ):
            raise ValueError(
                "A follow-up recommendation may reference only "
                "development and validation evidence."
            )

        if not any(
            path.startswith("stages.validation.")
            for path in next_step.evidence_refs
        ):
            raise ValueError(
                "A follow-up experiment requires at least one "
                "validation evidence reference. Without validation "
                "evidence, recommend collecting more evidence."
            )

    validate_paths(
        next_step.evidence_refs,
        label="Next-step recommendation",
    )

class InterpretationPayload(dict):
    """
    JSON-serializable dictionary with a readable string representation.

    Existing chat persistence uses string interpolation for the
    interpretation. This preserves that behaviour while the frontend
    consumes the structured dictionary.
    """

    def __str__(self) -> str:
        lines = [
            "## Research interpretation",
            "",
            self.get("executive_summary", ""),
            "",
            (
                "**Overall assessment:** "
                + str(
                    self.get("overall_assessment", "not_assessed")
                ).replace("_", " ")
            ),
        ]

        findings = self.get("findings") or []

        if findings:
            lines.extend(["", "### Key findings"])

            for finding in findings:
                lines.append(
                    f"- **{finding.get('title', 'Finding')}** "
                    f"({finding.get('stage', 'unknown')}): "
                    f"{finding.get('explanation', '')}"
                )

        validation = self.get("validation_assessment") or {}

        if validation:
            lines.extend([
                "",
                "### Validation assessment",
                (
                    f"**{str(validation.get('status', 'unknown')).replace('_', ' ')}:** "
                    f"{validation.get('explanation', '')}"
                ),
            ])

        limitations = self.get("limitations") or []

        if limitations:
            lines.extend(["", "### Limitations"])

            for limitation in limitations:
                lines.append(
                    f"- {limitation.get('description', '')}"
                )

        next_step = self.get("next_step") or {}

        lines.extend([
            "",
            "### Recommended next step",
            f"**{next_step.get('title', 'No recommendation')}**",
            next_step.get("rationale", ""),
        ])

        if next_step.get("research_question"):
            lines.extend([
                "",
                f"Research question: {next_step['research_question']}",
                f"Hypothesis: {next_step.get('hypothesis', '')}",
                f"Single change: {next_step.get('single_change', '')}",
            ])

        return "\n".join(lines)