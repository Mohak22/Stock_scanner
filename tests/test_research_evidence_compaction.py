# -*- coding: utf-8 -*-
"""
Created on Tue Dec 15 23:11:40 2026

@author: mohak
"""


from api.research_assistant.router import _compact_evidence
from api.research_campaigns.evidence import (
    development_validation_evidence,
)


def make_stage():
    return {
        "summary": {"signal_count": 100},
        "performance": {"T1": {"mean_return": 0.02}},
        "diagnostics": {"sample_size": 100},
        "analysis": {
            "by_feature": {
                "RSI": {
                    "column": "RSI",
                    "buckets": {
                        "Q1_LOW": {
                            "signal_count": 25,
                            "feature_min": 10,
                            "feature_max": 30,
                            "performance": {"T1": {"mean_return": 0.03}},
                        }
                    },
                }
            },
            "by_market_regime": {
                "BULL": {
                    "signal_count": 60,
                    "performance": {"T1": {"mean_return": 0.04}},
                },
                "BEAR": {
                    "signal_count": 20,
                    "performance": {"T1": {"mean_return": -0.01}},
                },
            },
            "by_stock": {"SECRET_STOCK": {"return": 0.99}},
        },
        "cost_analysis": {
            "model": "fixed_bps",
            "assumptions": {"slippage_bps": 5},
            "effective_buy_cost_pct": 0.05,
            "effective_sell_cost_pct": 0.05,
            "excluded_costs": ["DP charges"],
            "by_horizon": {"T1": {"net_return": 0.01}},
        },
        "survivorship_sensitivity": {
            "method": "top_return_concentration_exclusion",
            "interpretation": "Descriptive stress test",
            "top_fraction": 0.1,
            "by_horizon": {
                "T1": {
                    "symbols_with_valid_outcomes": 50,
                    "excluded_top_symbols_count": 5,
                    "remaining_symbols_with_signals": 45,
                    "all_symbols_average_return": 0.03,
                    "remaining_average_return": 0.01,
                    "remaining_median_return": 0.008,
                    "remaining_observations": 90,
                    "symbol_names": ["SECRET_STOCK"],
                }
            },
        },
        "random_baseline": {"T1": {"p_value": 0.04}},
        "warnings": ["Illustrative warning"],
        "signals": [{"raw_signal": "must_not_be_forwarded"}],
    }


def test_compaction_preserves_decision_relevant_evidence():
    result = {
        "research_config": {
            "research_question": "Test hypothesis",
            "hypothesis": "Test returns",
            "development_start": "2022-01-01",
            "development_end": "2023-12-31",
            "holdout_start": "2024-01-01",
            "holdout_end": "2024-06-30",
            "evaluation_horizons": [1, 3, 5],
            "temporal_convention": "next_session_open",
        },
        "development": make_stage(),
        "validation": make_stage(),
        "final_holdout": make_stage(),
    }

    compact = _compact_evidence(result)
    development = compact["stages"]["development"]

    assert development["analysis"]["by_feature"]["RSI"]["buckets"]["Q1_LOW"]["signal_count"] == 25
    assert development["analysis"]["by_market_regime"]["BULL"]["signal_count"] == 60

    assert development["cost_analysis"]["model"] == "fixed_bps"
    assert development["cost_analysis"]["by_horizon"]["T1"]["net_return"] == 0.01

    sensitivity = development["survivorship_sensitivity"]
    assert sensitivity["by_horizon"]["T1"]["remaining_observations"] == 90
    assert "symbol_names" not in sensitivity["by_horizon"]["T1"]

    assert development["random_baseline"]["T1"]["p_value"] == 0.04
    assert development["warnings"] == ["Illustrative warning"]

    # Raw rows and per-stock breakdowns must not reach the LLM.
    assert "signals" not in development
    assert "by_stock" not in development["analysis"]


def test_compaction_limits_feature_count_to_twelve():
    stage = make_stage()
    stage["analysis"]["by_feature"] = {
        f"FEATURE_{i}": {"column": f"FEATURE_{i}", "buckets": {}}
        for i in range(20)
    }

    compact = _compact_evidence({"development": stage})

    assert len(compact["stages"]["development"]["analysis"]["by_feature"]) == 12


def test_followup_evidence_excludes_final_holdout():
    compact = _compact_evidence({
        "development": make_stage(),
        "validation": make_stage(),
        "final_holdout": make_stage(),
        "research_config": {
            "research_question": "Test",
            "holdout_start": "2024-01-01",
            "evaluation_horizons": [1, 3, 5],
        },
    })

    followup = development_validation_evidence(compact)

    assert "development" in followup["stages"]
    assert "validation" in followup["stages"]
    assert "final_holdout" not in followup["stages"]
    assert "holdout_start" not in followup["research_config"]
