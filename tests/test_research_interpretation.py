# -*- coding: utf-8 -*-
"""
Created on Tue Dec 15 23:36:02 2026

@author: mohak
"""


import sys
from types import ModuleType, SimpleNamespace

from api.research_assistant.router import _interpret_evidence


def test_interpret_evidence_preserves_usage_contract_and_guardrails(
    monkeypatch,
):
    import google

    captured = {}

    class FakeGenerateContentConfig:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

    class FakeModels:
        def generate_content(self, **kwargs):
            captured.update(kwargs)

            return SimpleNamespace(
                text="### Research question\nTest interpretation.",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=120,
                    candidates_token_count=45,
                    total_token_count=165,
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

    evidence = {
        "research_config": {
            "hypothesis": "Test hypothesis",
        },
        "stages": {
            "development": {
                "summary": {"signal_count": 100},
            },
            "validation": None,
            "final_holdout": None,
        },
    }

    interpretation, usage = _interpret_evidence(evidence)

    assert "Test interpretation" in interpretation

    assert usage == {
        "input_tokens": 120,
        "output_tokens": 45,
        "total_tokens": 165,
        "provider": "gemini",
    }

    prompt = captured["contents"]

    assert (
        "Never use holdout evidence to design the next experiment."
        in prompt
    )
    assert "development and validation" in prompt
    assert "Never invent, estimate, recalculate, or assume a metric." in prompt

    config = captured["config"]

    assert config.kwargs["temperature"] == 0.2
    assert config.kwargs["max_output_tokens"] == 1100
