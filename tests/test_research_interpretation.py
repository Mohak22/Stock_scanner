# -*- coding: utf-8 -*-
"""
Created on Tue Dec 15 23:36:02 2026

@author: mohak
"""



import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

from api.research_assistant.interpretation import ResearchInterpretation
from api.research_assistant.router import _interpret_evidence

def make_evidence(include_validation=True):
    stages = {
        "development": {
            "summary": {
                "signal_count": 100,
            },
            "performance": {
                "T+5": {
                    "average_return": 2.1,
                    "observations": 90,
                },
            },
        },
        "final_holdout": None,
    }

    if include_validation:
        stages["validation"] = {
            "summary": {
                "signal_count": 60,
            },
            "performance": {
                "T+5": {
                    "average_return": 0.7,
                    "observations": 50,
                },
            },
        }
    else:
        stages["validation"] = None

    return {
        "research_config": {
            "research_question": (
                "Does the research condition identify strength?"
            ),
            "hypothesis": (
                "Signals have positive subsequent returns."
            ),
        },
        "stages": stages,
    }

def make_valid_interpretation():
    return {
        "schema_version": "1.0",
        "status": "complete",
        "research_question": (
            "Does the research condition identify strength?"
        ),
        "hypothesis": (
            "Signals have positive subsequent returns."
        ),
        "overall_assessment": "mixed_evidence",
        "executive_summary": (
            "Development and validation show different performance. "
            "The evidence does not establish a robust relationship."
        ),
        "findings": [
            {
                "stage": "cross_stage",
                "category": "validation",
                "title": "Performance deteriorated in validation",
                "explanation": (
                    "The validation-period average return is lower "
                    "than the development-period average."
                ),
                "evidence_refs": [
                    "stages.development.performance.T+5.average_return",
                    "stages.validation.performance.T+5.average_return",
                ],
            }
        ],
        "validation_assessment": {
            "status": "deteriorated",
            "explanation": (
                "The observed average return is lower in validation."
            ),
            "evidence_refs": [
                "stages.development.performance.T+5.average_return",
                "stages.validation.performance.T+5.average_return",
            ],
        },
        "limitations": [
            {
                "category": "sample_size",
                "description": (
                    "Signal counts do not necessarily represent "
                    "independent statistical samples."
                ),
                "evidence_refs": [
                    "stages.development.summary.signal_count",
                    "stages.validation.summary.signal_count",
                ],
            }
        ],
        "next_step": {
            "action": "follow_up_experiment",
            "title": "Investigate the validation deterioration",
            "rationale": (
                "A controlled test should investigate whether the "
                "observed deterioration is associated with one "
                "specific research dimension."
            ),
            "evidence_refs": [
                "stages.development.performance.T+5.average_return",
                "stages.validation.performance.T+5.average_return",
            ],
            "research_question": (
                "Does the relationship remain consistent across "
                "the validation period after one controlled change?"
            ),
            "hypothesis": (
                "The specified change may improve consistency "
                "across the evaluation periods."
            ),
            "single_change": (
                "Test one supported confirmation feature while "
                "preserving the evaluation protocol."
            ),
        },
    }

def install_fake_gemini(monkeypatch, interpretation_payload):
    import google

    captured = {}

    class FakeGenerateContentConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeModels:
        def generate_content(self, **kwargs):
            captured.update(kwargs)

            return SimpleNamespace(
                text=json.dumps(interpretation_payload),
                parsed=None,
                usage_metadata=SimpleNamespace(
                    prompt_token_count=240,
                    candidates_token_count=180,
                    total_token_count=420,
                ),
            )

    class FakeClient:
        def __init__(self, api_key):
            assert api_key == "test-key"
            self.models = FakeModels()

    fake_types = ModuleType("google.genai.types")
    fake_types.GenerateContentConfig = FakeGenerateContentConfig

    fake_genai = ModuleType("google.genai")
    fake_genai.Client = FakeClient
    fake_genai.types = fake_types

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)
    monkeypatch.setattr(
        google,
        "genai",
        fake_genai,
        raising=False,
    )

    return captured

def test_interpret_evidence_returns_structured_grounded_output(
    monkeypatch,
):
    payload = make_valid_interpretation()
    captured = install_fake_gemini(monkeypatch, payload)
    evidence = make_evidence()

    interpretation, usage = _interpret_evidence(evidence)

    assert interpretation["schema_version"] == "1.0"
    assert interpretation["overall_assessment"] == "mixed_evidence"
    assert (
        interpretation["next_step"]["action"]
        == "follow_up_experiment"
    )

    assert usage == {
        "input_tokens": 240,
        "output_tokens": 180,
        "total_tokens": 420,
        "provider": "gemini",
        "model": "gemini-3.5-flash-lite",
    }

    prompt = captured["contents"]

    assert (
        "Never include a final-holdout path in next_step.evidence_refs."
        in prompt
    )
    assert "Never invent, estimate, recalculate or assume any metric." in prompt
    assert (
        "stages.validation.performance.T+5.average_return"
        in prompt
    )

    config = captured["config"].kwargs

    assert config["temperature"] == 0.1
    assert config["max_output_tokens"] == 4096
    assert config["response_mime_type"] == "application/json"
    assert config["response_schema"] is ResearchInterpretation

    assert json.loads(json.dumps(interpretation))["status"] == "complete"
    assert "Research interpretation" in str(interpretation)

def test_interpretation_rejects_final_holdout_recommendation_reference(
    monkeypatch,
):
    payload = make_valid_interpretation()

    payload["next_step"]["evidence_refs"] = [
        "stages.final_holdout.performance.T+5.average_return"
    ]

    captured = install_fake_gemini(monkeypatch, payload)

    with pytest.raises(
        ValueError,
        match="may reference only development and validation",
    ):
        _interpret_evidence(make_evidence())

    assert (
        captured["config"].kwargs["response_schema"]
        is ResearchInterpretation
    )

def test_interpretation_rejects_invented_evidence_reference(
    monkeypatch,
):
    payload = make_valid_interpretation()

    payload["findings"][0]["evidence_refs"] = [
        "stages.development.performance.T+5.fabricated_metric"
    ]

    install_fake_gemini(monkeypatch, payload)

    with pytest.raises(
        ValueError,
        match="unsupported evidence reference",
    ):
        _interpret_evidence(make_evidence())

def test_interpretation_does_not_recommend_followup_without_validation(
    monkeypatch,
):
    payload = make_valid_interpretation()

    payload["status"] = "complete"
    payload["overall_assessment"] = "inconclusive"
    payload["findings"] = []

    payload["validation_assessment"] = {
        "status": "not_available",
        "explanation": (
            "No validation period was supplied for this experiment."
        ),
        "evidence_refs": [],
    }

    payload["limitations"] = [
        {
            "category": "missing_stage",
            "description": (
                "Validation evidence is not available."
            ),
            "evidence_refs": [],
        }
    ]

    payload["next_step"] = {
        "action": "collect_more_evidence",
        "title": "Collect validation evidence",
        "rationale": (
            "A separate validation period is needed before "
            "a follow-up experiment can be justified."
        ),
        "evidence_refs": [
            "stages.development.summary.signal_count",
        ],
        "research_question": None,
        "hypothesis": None,
        "single_change": None,
    }

    install_fake_gemini(monkeypatch, payload)

    interpretation, _ = _interpret_evidence(
        make_evidence(include_validation=False)
    )

    assert (
        interpretation["next_step"]["action"]
        == "collect_more_evidence"
    )

    assert (
        interpretation["validation_assessment"]["status"]
        == "not_available"
    )
    

def test_interpretation_rejects_truncated_gemini_json(
    monkeypatch,
):
    import google

    class FakeGenerateContentConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeModels:
        def generate_content(self, **kwargs):
            return SimpleNamespace(
                text='{"schema_version": "1.0", "status": "complete"',
                parsed=None,
                usage_metadata=SimpleNamespace(
                    prompt_token_count=100,
                    candidates_token_count=20,
                    total_token_count=120,
                ),
            )

    class FakeClient:
        def __init__(self, api_key):
            self.models = FakeModels()

    fake_types = ModuleType("google.genai.types")
    fake_types.GenerateContentConfig = FakeGenerateContentConfig

    fake_genai = ModuleType("google.genai")
    fake_genai.Client = FakeClient
    fake_genai.types = fake_types

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)
    monkeypatch.setattr(
        google,
        "genai",
        fake_genai,
        raising=False,
    )

    with pytest.raises(
        RuntimeError,
        match="invalid structured interpretation",
    ):
        _interpret_evidence(make_evidence())