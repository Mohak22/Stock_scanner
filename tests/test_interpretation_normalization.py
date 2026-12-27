# -*- coding: utf-8 -*-
"""
Created on Sat Dec 26 13:37:34 2026

@author: mohak
"""


from api.research_assistant.interpretation import (
    ResearchInterpretation,
)


def test_insufficient_evidence_normalizes_overall_assessment():

    payload = {
        "schema_version": "1.0",
        "status": "insufficient_evidence",
        "research_question": "Test research question",
        "hypothesis": "Test hypothesis",
        "overall_assessment": "potential_signal",
        "executive_summary": "There is insufficient evidence.",
        "findings": [],
        "validation_assessment": {
            "status": "insufficient",
            "explanation": "Insufficient validation evidence.",
            "evidence_refs": [],
        },
        "limitations": [],
        "next_step": {
            "action": "collect_more_evidence",
            "title": "Collect more evidence",
            "rationale": "More validation data is required.",
            "evidence_refs": [],
        },
    }

    result = ResearchInterpretation.model_validate(payload)

    assert result.status == "insufficient_evidence"
    assert result.overall_assessment == "not_assessed"
    assert result.next_step.action == "collect_more_evidence"


def test_complete_interpretation_keeps_its_assessment():

    payload = {
        "schema_version": "1.0",
        "status": "complete",
        "research_question": "Test research question",
        "hypothesis": "Test hypothesis",
        "overall_assessment": "potential_signal",
        "executive_summary": "Evidence supports further investigation.",
        "findings": [],
        "validation_assessment": {
            "status": "consistent",
            "explanation": "Validation evidence is consistent.",
            "evidence_refs": [
                "stages.validation.performance.sample_size"
            ],
        },
        "limitations": [],
        "next_step": {
            "action": "no_recommendation",
            "title": "No recommendation",
            "rationale": "No further experiment selected.",
            "evidence_refs": [],
        },
    }

    result = ResearchInterpretation.model_validate(payload)

    assert result.status == "complete"
    assert result.overall_assessment == "potential_signal"
