
from __future__ import annotations
# -*- coding: utf-8 -*-
"""
Created on Mon Nov 16 14:34:18 2026

@author: mohak


AI Research Assistant API
-------------------------
Includes:
- Research proposal generation and validation
- Human approval and rejection
- Deterministic experiment execution
- GitHub experiment persistence
- Evidence interpretation
- Persistent research campaign orchestration
- Auto and semi-auto campaign modes
- Campaign recovery after application restart

The deterministic Python research executor remains the source of truth.
The LLM is used only for proposal design and evidence interpretation.
"""


from datetime import datetime, timezone
from uuid import UUID, uuid4
from typing import Any, Literal
import threading
import logging
import asyncio
import json

from fastapi import (
    APIRouter,
    HTTPException,
    BackgroundTasks,
)
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from api.integrations.supabase_client import get_supabase_client
from api.research.models import ResearchRequest
from api.research.job import JobStatus, job_store
from api.research_agent.agent import (
    propose_next_experiment,
    get_agent_provider,
)

from api.research_agent.guardrails import (
    Agent2GuardrailError,
    validate_agent_2_proposal,
)

from api.research_agent.models import Agent2Request

from api.research_assistant.conversation import (
    router as conversation_router,
)

from api.data.github_data import ResearchDataRepository

from api.research.executor import (
    execute_research,
    ResearchCancelled,
)

from api.research.experiment_api import (
    SaveExperimentRequest,
    save_experiment,
)

from api.research_campaigns.service import (
    create_campaign_for_proposal,
    get_campaign,
    update_campaign,
)

# Campaign modules
from api.research_campaigns.service import (
    get_campaign,
    update_campaign,
)

from api.research_campaigns.followup import (
    build_followup_design,
)

from api.research_campaigns.policy import (
    decide_campaign_next_step,
)

from api.research_campaigns.proposal_persistence import (
    persist_campaign_followup_proposal,
)


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/ai-research",
    tags=["ai-research-assistant"],
)

router.include_router(conversation_router)


# ============================================================
# REQUEST MODELS
# ============================================================

class CreateSessionRequest(BaseModel):
    title: str = Field(
        default="New Research Chat",
        min_length=1,
        max_length=120,
    )


class RenameSessionRequest(BaseModel):
    title: str = Field(
        min_length=1,
        max_length=120,
    )
    
    
class ProposalRequest(BaseModel):
    research_question: str = Field(min_length=5, max_length=1000)
    hypothesis: str = Field(min_length=5, max_length=1000)
    base_research_request: ResearchRequest
    campaign_mode: Literal["auto", "semi_auto"] = "semi_auto"


class ApprovalRequest(BaseModel):
    acknowledge_development_only: bool = False


class RejectionRequest(BaseModel):
    reason: str = Field(
        default="Rejected by user",
        max_length=1000,
    )


# ============================================================
# GENERAL HELPERS
# ============================================================

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _db():
    return get_supabase_client()


def _first_row(response: Any) -> dict:
    rows = response.data or []

    if not rows:
        raise RuntimeError(
            "Database operation returned no record."
        )

    return rows[0]


def _tokens_used(usage: dict) -> int:
    total = usage.get("total_tokens")

    if total is not None:
        return int(total)

    input_tokens = (
        usage.get("input_tokens")
        or usage.get("prompt_tokens")
        or 0
    )

    output_tokens = (
        usage.get("output_tokens")
        or usage.get("completion_tokens")
        or 0
    )

    return int(input_tokens) + int(output_tokens)


def _get_session(session_id: UUID) -> dict:
    response = (
        _db()
        .table("chat_sessions")
        .select("*")
        .eq("status", "active")
        .order("updated_at", desc=True)
        .limit(50)
        .execute()
    )

    rows = response.data or []

    if not rows:
        raise HTTPException(
            status_code=404,
            detail="Research chat session not found.",
        )

    if rows[0]["status"] != "active":
        raise HTTPException(
            status_code=409,
            detail="This research chat session is not active.",
        )

    return rows[0]


def _get_ledger_entry(
    db,
    session_id: str,
    ledger_id: str,
) -> dict:

    response = (
        db.table("research_ledger")
        .select("*")
        .eq("id", ledger_id)
        .eq("session_id", session_id)
        .limit(1)
        .execute()
    )

    rows = response.data or []

    if not rows:
        raise HTTPException(
            status_code=404,
            detail="Research proposal not found.",
        )

    return rows[0]


def _get_campaign_for_ledger(
    db,
    ledger: dict,
) -> dict | None:

    campaign_id = ledger.get("campaign_id")

    if not campaign_id:
        return None

    return get_campaign(db, campaign_id)


# ============================================================
# SESSION MANAGEMENT
# ============================================================

@router.post("/sessions", status_code=201)
def create_session(
    request: CreateSessionRequest,
) -> dict:

    try:
        row = _first_row(
            _db()
            .table("chat_sessions")
            .insert({
                "title": request.title.strip(),
                "status": "active",
                "metadata": {},
            })
            .execute()
        )

        return {
            "success": True,
            "session": row,
        }

    except Exception as exc:
        logger.exception(
            "Could not create research session."
        )

        raise HTTPException(
            status_code=502,
            detail="Could not create research session.",
        ) from exc


@router.get("/sessions")
def list_sessions() -> dict:

    try:
        response = (
            _db()
            .table("chat_sessions")
            .select("*")
            .order("updated_at", desc=True)
            .limit(50)
            .execute()
        )

        return {
            "sessions": response.data or [],
        }

    except Exception as exc:
        logger.exception("Could not load research sessions.")

        raise HTTPException(
            status_code=502,
            detail="Could not load research sessions.",
        ) from exc


@router.patch("/sessions/{session_id}")
def rename_session(
    session_id: UUID,
    request: RenameSessionRequest,
) -> dict:

    _get_session(session_id)

    title = request.title.strip()

    if not title:
        raise HTTPException(
            status_code=400,
            detail="Chat title cannot be empty.",
        )

    try:
        response = (
            _db()
            .table("chat_sessions")
            .update({
                "title": title,
                "updated_at": _now(),
            })
            .eq("id", str(session_id))
            .in_("status", ["active", "archived"])
            .select("*")
            .execute()
        )

        if not response.data:
            raise HTTPException(
                status_code=404,
                detail="Chat not found.",
            )

        return {
            "success": True,
            "session": response.data[0],
        }

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception("Could not rename research chat.")

        raise HTTPException(
            status_code=502,
            detail="Could not rename research chat.",
        ) from exc
        
        
@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: UUID,
) -> dict:

    _get_session(session_id)

    try:
        response = (
            _db()
            .table("chat_sessions")
            .update({
                "status": "deleted",
                "updated_at": _now(),
            })
            .eq("id", str(session_id))
            .eq("status", "active")
            .select("id")
            .execute()
        )

        if not response.data:
            raise HTTPException(
                status_code=404,
                detail="Chat not found.",
            )

        return {
            "success": True,
            "deleted_session_id": str(session_id),
        }

    except HTTPException:
        raise

    except Exception as exc:
        logger.exception("Could not delete research chat.")

        raise HTTPException(
            status_code=502,
            detail="Could not delete research chat.",
        ) from exc

        
@router.get("/sessions/{session_id}/messages")
def get_session_messages(
    session_id: UUID,
) -> dict:

    _get_session(session_id)

    try:
        response = (
            _db()
            .table("chat_messages")
            .select("*")
            .eq("session_id", str(session_id))
            .order("created_at", desc=False)
            .limit(200)
            .execute()
        )

        return {
            "session_id": str(session_id),
            "messages": response.data or [],
        }

    except Exception as exc:
        logger.exception("Could not load chat messages.")

        raise HTTPException(
            status_code=502,
            detail="Could not load chat messages.",
        ) from exc


# ============================================================
# ORIGINAL PROPOSAL WORKFLOW
# ============================================================

@router.post("/sessions/{session_id}/propose")
def propose_experiment(
    session_id: UUID,
    request: ProposalRequest,
) -> dict:

    _get_session(session_id)

    db = _db()

    run_id = str(uuid4())
    thread_id = str(session_id)

    provider = get_agent_provider()
    started_at = _now()

    agent_request = Agent2Request(
        research_question=request.research_question,
        hypothesis=request.hypothesis,
        base_research_request=request.base_research_request,
        latest_result={},
        experiment_history=[],
    )

    try:

        # 1. Persist user message.
        db.table("chat_messages").insert({
            "session_id": str(session_id),
            "role": "user",
            "content": request.research_question,
            "metadata": {
                "hypothesis": request.hypothesis,
            },
        }).execute()

        # 2. Create agent run.
        db.table("agent_runs").insert({
            "id": run_id,
            "session_id": str(session_id),
            "thread_id": thread_id,
            "status": "running",
            "current_step": "generating_proposal",
            "provider": provider,
            "input_data": agent_request.model_dump(
                mode="json"
            ),
            "output_data": {},
            "started_at": started_at,
        }).execute()

        # 3. Existing Agent 2.
        response = propose_next_experiment(agent_request)

        # 4. Existing deterministic guardrails.
        validated = validate_agent_2_proposal(
            agent_request,
            response.proposal,
        )

        proposal_data = validated.model_dump(
            mode="json"
        )

        usage = response.usage or {}
        token_count = _tokens_used(usage)

        # 5. Persist agent output.
        db.table("agent_runs").update({
            "status": "running",
            "current_step": "saving_proposal",
            "model": response.model,
            "tokens_used": token_count,
            "output_data": {
                "proposal": proposal_data,
                "usage": usage,
            },
        }).eq("id", run_id).execute()

        # 6. Create ledger entry.
        ledger = _first_row(
            db.table("research_ledger").insert({
                "session_id": str(session_id),
                "agent_run_id": run_id,
                "hypothesis": validated.hypothesis,
                "hypothesis_family": None,
                "status": "proposed",
                "approval_status": "pending",
                "proposal": proposal_data,
                "decision": {},
                "evidence_summary": {},
            }).execute()
        )

        # 6A. Create the persistent campaign.
        # This does not approve or execute the initial experiment.
        campaign = create_campaign_for_proposal(
            db=db,
            session_id=str(session_id),
            ledger_id=str(ledger["id"]),
            run_id=run_id,
            mode=request.campaign_mode,
            research_request_data=proposal_data["research_request"],
        )
        
        # 7. Save assistant response.
        db.table("chat_messages").insert({
            "session_id": str(session_id),
            "role": "assistant",
            "content": (
                f"Experiment proposal: "
                f"{validated.research_question}\n\n"
                f"Hypothesis: {validated.hypothesis}\n\n"
                f"Rationale: {validated.rationale}\n\n"
                f"Expected learning: "
                f"{validated.expected_learning}\n\n"
                "This proposal has not been executed. "
                "Explicit approval is required."
            ),
            "metadata": {
                "agent_run_id": run_id,
                "ledger_id": ledger["id"],
                "proposal": proposal_data,
                "campaign_id": campaign["id"],
                "campaign_mode": campaign["mode"],
            },
        }).execute()

        # 8. Await approval.
        db.table("agent_runs").update({
            "status": "awaiting_approval",
            "current_step": "awaiting_human_approval",
            "completed_at": _now(),
            "updated_at": _now(),
        }).eq("id", run_id).execute()

        # 9. Update session.
        db.table("chat_sessions").update({
            "updated_at": _now(),
        }).eq("id", str(session_id)).execute()

        return {
            "success": True,
            "session_id": str(session_id),
            "agent_run_id": run_id,
            "ledger_id": ledger["id"],
            "status": "awaiting_approval",
            "proposal": proposal_data,
            "model": response.model,
            "usage": usage,
            "campaign_id": campaign["id"],
            "campaign_mode": campaign["mode"],
            "campaign_status": campaign["status"],
        }

    except Agent2GuardrailError as exc:

        _mark_failed(db, run_id, str(exc))

        raise HTTPException(
            status_code=422,
            detail=(
                "Proposal rejected by research guardrails: "
                f"{exc}"
            ),
        ) from exc

    except HTTPException:
        raise

    except Exception as exc:

        logger.exception(
            "Research proposal workflow failed. Run ID: %s",
            run_id,
        )

        _mark_failed(db, run_id, str(exc))

        raise HTTPException(
            status_code=502,
            detail=(
                "Could not complete research proposal: "
                f"{type(exc).__name__}: {exc}"
            ),
        ) from exc


def _mark_failed(
    db,
    run_id: str,
    error: str,
) -> None:

    try:
        db.table("agent_runs").update({
            "status": "failed",
            "current_step": "failed",
            "error_message": error[:2000],
            "completed_at": _now(),
            "updated_at": _now(),
        }).eq("id", run_id).execute()

    except Exception:
        logger.exception(
            "Could not persist failed agent run: %s",
            run_id,
        )


# ============================================================
# EVIDENCE COMPACTION AND INTERPRETATION
# ============================================================

def _compact_evidence(result: dict) -> dict:
    """
    Prepare bounded, decision-relevant evidence for AI interpretation.

    Retains:
    - Summary and aggregate performance.
    - Feature bucket performance.
    - Gross and net returns.
    - Feature ranges.
    - Sample-quality flags.
    - Market regime results.
    - Cost assumptions.
    - Random baseline.
    - Concentration sensitivity.

    Excludes raw signal rows and per-stock breakdowns.
    """

    evidence = {}

    for stage in (
        "development",
        "validation",
        "final_holdout",
    ):

        stage_result = result.get(stage)

        if not isinstance(stage_result, dict):
            evidence[stage] = None
            continue

        analysis = stage_result.get("analysis") or {}

        # --------------------------------------------------
        # FEATURE EVIDENCE
        # --------------------------------------------------

        compact_features = {}

        by_feature = analysis.get("by_feature") or {}

        for feature_name, feature_data in list(
            by_feature.items()
        )[:12]:

            if not isinstance(feature_data, dict):
                continue

            compact_buckets = {}

            for bucket_name, bucket_data in (
                feature_data.get("buckets") or {}
            ).items():

                if not isinstance(bucket_data, dict):
                    continue

                compact_buckets[str(bucket_name)] = {
                    "signal_count": bucket_data.get(
                        "signal_count"
                    ),
                    "feature_min": bucket_data.get(
                        "feature_min"
                    ),
                    "feature_max": bucket_data.get(
                        "feature_max"
                    ),
                    "sample_quality": bucket_data.get(
                        "sample_quality"
                    ),
                    "minimum_sample_size": bucket_data.get(
                        "minimum_sample_size"
                    ),
                    "performance": bucket_data.get(
                        "performance",
                        {},
                    ),
                    "net_performance": bucket_data.get(
                        "net_performance",
                        {},
                    ),
                }

            compact_features[str(feature_name)] = {
                "column": feature_data.get("column"),
                "buckets": compact_buckets,
            }

        # --------------------------------------------------
        # MARKET REGIME EVIDENCE
        # --------------------------------------------------

        compact_regimes = {}

        by_regime = analysis.get("by_market_regime") or {}

        for regime in (
            "BULL",
            "NEUTRAL",
            "BEAR",
        ):

            regime_data = by_regime.get(regime)

            if not isinstance(regime_data, dict):
                continue

            compact_regimes[regime] = {
                "signal_count": regime_data.get(
                    "signal_count"
                ),
                "performance": regime_data.get(
                    "performance",
                    {},
                ),
            }

        # --------------------------------------------------
        # TRANSACTION COSTS
        # --------------------------------------------------

        cost_analysis = (
            stage_result.get("cost_analysis") or {}
        )

        compact_costs = {
            "model": cost_analysis.get("model"),
            "assumptions": cost_analysis.get(
                "assumptions",
                {},
            ),
            "effective_buy_cost_pct": cost_analysis.get(
                "effective_buy_cost_pct"
            ),
            "effective_sell_cost_pct": cost_analysis.get(
                "effective_sell_cost_pct"
            ),
            "excluded_costs": cost_analysis.get(
                "excluded_costs",
                [],
            ),
            "by_horizon": cost_analysis.get(
                "by_horizon",
                {},
            ),
        }

        # --------------------------------------------------
        # SURVIVORSHIP / CONCENTRATION SENSITIVITY
        # --------------------------------------------------

        sensitivity = (
            stage_result.get("survivorship_sensitivity") or {}
        )

        compact_sensitivity = {
            "method": sensitivity.get("method"),
            "interpretation": sensitivity.get(
                "interpretation"
            ),
            "top_fraction": sensitivity.get(
                "top_fraction"
            ),
            "by_horizon": {},
        }

        for horizon, horizon_data in (
            sensitivity.get("by_horizon") or {}
        ).items():

            if not isinstance(horizon_data, dict):
                continue

            compact_sensitivity["by_horizon"][horizon] = {
                key: horizon_data.get(key)
                for key in (
                    "symbols_with_valid_outcomes",
                    "excluded_top_symbols_count",
                    "remaining_symbols_with_signals",
                    "all_symbols_average_return",
                    "remaining_average_return",
                    "remaining_median_return",
                    "remaining_observations",
                )
            }

        evidence[stage] = {
            "summary": stage_result.get(
                "summary",
                {},
            ),
            "performance": stage_result.get(
                "performance",
                {},
            ),
            "diagnostics": stage_result.get(
                "diagnostics",
                {},
            ),
            "analysis": {
                "by_feature": compact_features,
                "by_market_regime": compact_regimes,
            },
            "cost_analysis": compact_costs,
            "survivorship_sensitivity": compact_sensitivity,
            "random_baseline": stage_result.get(
                "random_baseline",
                {},
            ),
            "warnings": stage_result.get(
                "warnings",
                [],
            ),
        }

    return {
        "research_config": {
            key: result.get(
                "research_config",
                {},
            ).get(key)
            for key in (
                "research_question",
                "hypothesis",
                "development_start",
                "development_end",
                "validation_start",
                "validation_end",
                "holdout_start",
                "holdout_end",
                "evaluation_horizons",
                "temporal_convention",
            )
        },
        "stages": evidence,
    }


def _mark_research_cancelled(
    db,
    run_id: str,
    ledger_id: str,
    reason: str,
) -> None:
    """Persist cancellation without classifying it as execution failure."""

    try:
        db.table("agent_runs").update({
            "status": "cancelled",
            "current_step": "cancelled_by_user",
            "error_message": reason[:2000],
            "completed_at": _now(),
            "updated_at": _now(),
        }).eq("id", run_id).execute()

    except Exception:
        logger.exception(
            "Could not persist cancelled agent run: %s",
            run_id,
        )

    try:
        db.table("research_ledger").update({
            "status": "cancelled",
            "decision": {
                "execution_status": "cancelled",
                "reason": reason[:1000],
            },
            "updated_at": _now(),
        }).eq("id", ledger_id).execute()

    except Exception:
        logger.exception(
            "Could not persist cancelled research ledger: %s",
            ledger_id,
        )

    finally:
        job_store.update(
            run_id,
            status=JobStatus.CANCELLED,
            stage="Research cancelled by user",
            error=reason,
        )
        
        
def _interpret_evidence(
    evidence: dict,
) -> tuple[dict, dict]:
    """
    Produce a structured interpretation grounded in deterministic
    research evidence.

    The LLM cannot introduce new metrics or use unsupported evidence
    references. Python validates every reference before persistence.
    """

    import json
    import os

    from google import genai
    from google.genai import types

    from api.research_assistant.interpretation import (
        InterpretationPayload,
        ResearchInterpretation,
        collect_evidence_reference_paths,
        validate_interpretation_references,
    )

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not configured."
        )

    model = os.getenv(
        "RESEARCH_INTERPRETATION_MODEL",
        "gemini-3.5-flash-lite",
    )

    client = genai.Client(api_key=api_key)

    research_config = evidence.get("research_config") or {}

    evidence_json = json.dumps(
        evidence,
        default=str,
        separators=(",", ":"),
    )

    reference_paths = collect_evidence_reference_paths(
        evidence
    )

    reference_catalog = json.dumps(
        reference_paths,
        separators=(",", ":"),
    )

    prompt = f"""
You are the quantitative research analyst for Stock Scanner.

Your task is to interpret deterministic research evidence and return
one structured ResearchInterpretation object.

The Python research engine is the source of truth.
You do not calculate, estimate, reconstruct or invent metrics.

============================================================
NON-NEGOTIABLE RULES
============================================================

1. Use only the supplied research evidence.
2. Never invent, estimate, recalculate or assume any metric.
   This includes returns, counts, sample sizes, p-values,
   percentages, dates, feature values or statistical conclusions.
3. Never confuse signal counts with independent statistical samples.
4. Never call a result statistically significant unless the supplied
   evidence explicitly supports that statement.
5. Never describe historical average returns alone as profitability,
   tradability or robustness.
6. Distinguish gross returns from estimated net returns.
7. Mention cost assumptions and excluded costs when supplied.
8. Random-baseline comparisons do not prove profitability.
9. Survivorship sensitivity is a concentration stress test, not proof
   that survivorship bias has been eliminated.
10. State missing evidence instead of filling gaps with assumptions.

============================================================
EVIDENCE REFERENCES — STRICT
============================================================

The evidence_reference_catalog contains the exact scalar paths
available for supporting claims.

Every finding MUST reference one or more exact paths from this catalog.

Do not create, modify, abbreviate or guess evidence paths.

The validation assessment must reference development or validation
evidence only.

A follow-up recommendation must:
- Reference only development and validation evidence.
- Include at least one validation evidence reference.
- Explain the specific uncertainty it intends to resolve.
- Propose exactly one isolated research change.

Never include a final-holdout path in next_step.evidence_refs.

Final-holdout results may be discussed in findings, but they must
never be used to design, justify or select the next experiment.

If the validation stage is missing or lacks substantive evidence,
do not recommend a follow-up experiment. Recommend collecting
validation evidence or state that no recommendation is justified.

============================================================
STAGE DISCIPLINE
============================================================

DEVELOPMENT:
- Exploratory evidence only.
- Identify patterns worth investigating.
- Do not present exploratory findings as established conclusions.

VALIDATION:
- Assess whether development findings are directionally consistent
  in the unseen validation period.
- Identify deterioration, improvement, contradiction or mixed results.
- Do not hide material instability.

FINAL HOLDOUT:
- Treat as final evaluation of a frozen protocol.
- Report it separately.
- Never use it to select the next experiment.

============================================================
FEATURE DEFINITIONS
============================================================

Stock RSI:
- RSI(9).
- Buckets: below 30, 30–40, 40–50, 50–60, 60–70, above 70.

Market RSI:
- NIFTY 50 RSI(9).
- Buckets: below 40, 40–60, above 60.

Relative volume:
- Today's traded volume divided by the average volume of the
  preceding 20 completed sessions.
- Today's volume is excluded from its own baseline.

Stock trend:
- UPTREND: close > EMA10 and EMA10 > EMA30.
- DOWNTREND: close < EMA10 and EMA10 < EMA30.
- SIDEWAYS: other observations after sufficient indicator history.

Market trend:
- Same EMA10/EMA30 definitions on NIFTY 50.
- Separate from the market regime classification.

Market regime:
- Existing 20-session NIFTY 50 trailing-return classification:
  BULL, NEUTRAL, BEAR.
- Do not confuse market trend with market regime.

Delivery percentage comparison:
- Delivery information has a one-session delay.
- For signal session T, latest available delivery percentage is T-1.
- Compare DELIV_PER[T-1] against the average of T-6 through T-2.
- The latest available observation is excluded from its own baseline.
- Missing delivery observations remain missing.
- Do not infer causality or accumulation.

Sample quality:
- Feature buckets below 30 observations are LOW_SAMPLE.
- Do not present low-sample buckets as reliable evidence.
- Mention sample counts alongside important findings.

============================================================
ANALYSIS REQUIREMENTS
============================================================

Review the following where supplied:

- Signal counts and valid outcome observations.
- Average and median forward returns.
- Positive-return percentages.
- Market-relative and excess returns.
- Performance across horizons.
- Feature bucket differences and sample quality.
- Market regime differences.
- Gross versus net performance.
- Random baseline and multiple-testing corrections.
- Concentration sensitivity and survivorship limitations.
- Cost assumptions, exclusions and research warnings.

Do not rank buckets as trading thresholds merely because one
has the highest historical average return.

Avoid strong conclusions where observations are sparse.

============================================================
OUTPUT LENGTH DISCIPLINE
============================================================

- Keep the executive summary concise and decision-relevant.
- Return no more than 4 findings.
- Keep each finding explanation to 2–3 sentences.
- Include only material limitations.
- Avoid repeating the same conclusion across multiple findings.
- Keep validation assessment focused on the comparison
  between development and validation.
- Do not omit important statistical caveats to save tokens.
- Return one complete JSON object with all required fields.
- Never intentionally shorten or leave the JSON incomplete.

============================================================
ASSESSMENT RULES
============================================================

Use overall_assessment as follows:

potential_signal:
- Evidence is worth further investigation.
- This is not a claim of profitability or robustness.

mixed_evidence:
- Results differ materially across stages, horizons or dimensions.

weak_evidence:
- Available evidence does not provide meaningful support.

inconclusive:
- Evidence is insufficient or conflicting for a reliable assessment.

not_assessed:
- There is not enough substantive evidence to assess the hypothesis.

For validation_assessment, select exactly one:
- consistent
- deteriorated
- improved
- mixed
- not_available
- insufficient

============================================================
NEXT-STEP PLACEHOLDER — PYTHON OWNS THE DECISION
============================================================

The next_step field is mandatory for the structured output schema.

However, you MUST NOT choose or design the next experiment.

A deterministic Python recommendation engine will replace this
field after your structured interpretation has been validated.

Always return this placeholder:

{{
  "action": "no_recommendation",
  "title": "Awaiting deterministic evidence assessment",
  "rationale": "Python will select the next step from measured development and validation evidence.",
  "evidence_refs": [],
  "research_question": null,
  "hypothesis": null,
  "single_change": null
}}

Do not generate a research question, hypothesis, feature filter,
threshold change, or experimental direction in this placeholder.

Never include a final-holdout path in next_step.evidence_refs.

Continue to interpret the supplied findings, validation evidence,
limitations, and overall assessment normally.

============================================================
OUTPUT
============================================================


Return only the structured ResearchInterpretation schema.

The research question and hypothesis must be taken from the supplied
research configuration. Do not rewrite them into a different hypothesis.

Keep findings concise and decision-relevant.

Research configuration:
{json.dumps(research_config, default=str, separators=(",", ":"))}

Evidence reference catalog:
{reference_catalog}

Research evidence:
{evidence_json}
"""

    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=4096,
            response_mime_type="application/json",
            response_schema=ResearchInterpretation,
        ),
    )

    parsed = getattr(
        response,
        "parsed",
        None,
    )

    if isinstance(parsed, ResearchInterpretation):
        interpretation = parsed

    elif isinstance(parsed, dict):
        interpretation = ResearchInterpretation.model_validate(
            parsed
        )

    else:
        response_text = getattr(
            response,
            "text",
            None,
        )

        if not response_text:
            raise RuntimeError(
                "Gemini returned an empty structured interpretation."
            )

        try:
            interpretation = ResearchInterpretation.model_validate_json(
                response_text
            )
        except Exception as exc:
            raise RuntimeError(
                "Gemini returned an invalid structured interpretation: "
                f"{exc}"
            ) from exc

    validate_interpretation_references(
        interpretation,
        evidence,
    )

    usage_metadata = getattr(
        response,
        "usage_metadata",
        None,
    )

    usage = {
        "input_tokens": (
            getattr(
                usage_metadata,
                "prompt_token_count",
                0,
            ) or 0
        ),
        "output_tokens": (
            getattr(
                usage_metadata,
                "candidates_token_count",
                0,
            ) or 0
        ),
        "total_tokens": (
            getattr(
                usage_metadata,
                "total_token_count",
                0,
            ) or 0
        ),
        "provider": "gemini",
        "model": model,
    }

    return (
        InterpretationPayload(
            interpretation.model_dump(mode="json")
        ),
        usage,
    )


def _interpret_evidence_with_evidence_driven_recommendation(
    evidence: dict,
    research_request,
) -> tuple[dict, dict]:
    """
    Run the structured LLM interpretation, then replace its next-step
    suggestion with the deterministic evidence-driven recommendation.

    Gemini interprets the results.
    Python determines the next research direction.
    """

    from api.research_assistant.interpretation import (
        InterpretationPayload,
        ResearchInterpretation,
        validate_interpretation_references,
    )

    from api.research_assistant.recommendations import (
        build_evidence_driven_recommendation,
    )

    interpretation, usage = _interpret_evidence(evidence)

    # Preserve the existing graceful fallback when AI interpretation
    # is unavailable. Campaign progression will pause safely because
    # no structured recommendation exists.
    if not isinstance(interpretation, dict):
        return interpretation, usage

    recommendation = build_evidence_driven_recommendation(
        evidence=evidence,
        research_request=research_request,
        interpretation_status=interpretation.get("status"),
    )

    # Replace the LLM-generated next_step entirely.
    # All other structured interpretation fields are preserved.
    interpretation_data = dict(interpretation)
    interpretation_data["next_step"] = recommendation

    validated = ResearchInterpretation.model_validate(
        interpretation_data
    )

    # Validate every reference again against the actual compact
    # evidence supplied to the interpretation workflow.
    validate_interpretation_references(
        validated,
        evidence,
    )

    return (
        InterpretationPayload(
            validated.model_dump(mode="json")
        ),
        usage,
    )


# ============================================================
# CAMPAIGN COMPLETION AND PROGRESSION
# ============================================================

def _set_campaign_failure(
    db,
    campaign_id: str,
    reason: str,
) -> None:
    """Best-effort campaign failure persistence."""

    try:

        campaign = get_campaign(db, campaign_id)

        if campaign.get("status") in {
            "completed",
            "stopped",
            "failed",
        }:
            return

        update_campaign(
            db,
            campaign_id,
            values={
                "status": "failed",
                "next_action": "manual_review",
                "stop_reason": reason[:1000],
            },
        )

    except Exception:
        logger.exception(
            "Could not update campaign failure: %s",
            campaign_id,
        )


def _complete_campaign(
    db,
    campaign: dict,
    ledger_id: str,
) -> dict:
    """
    Record one completed campaign experiment.

    The status transition running -> analysing is the campaign
    progression claim. A second worker cannot claim the same
    running campaign concurrently.
    """

    campaign_id = str(campaign["id"])

    metadata = dict(campaign.get("metadata") or {})

    completed_ids = [
        str(value)
        for value in metadata.get(
            "completed_ledger_ids",
            [],
        )
    ]

    if str(ledger_id) in completed_ids:
        return get_campaign(db, campaign_id)

    completed_count = int(
        campaign.get("completed_experiments", 0)
    )

    maximum = int(
        campaign.get("max_experiments", 3)
    )

    if completed_count >= maximum:
        return update_campaign(
            db,
            campaign_id,
            values={
                "status": "completed",
                "next_action": "none",
                "stop_reason": (
                    "Campaign experiment limit reached."
                ),
            },
        )

    completed_ids.append(str(ledger_id))
    completed_count += 1

    metadata["completed_ledger_ids"] = completed_ids

    # Compare-and-set prevents duplicate completion increments.
    return update_campaign(
        db,
        campaign_id,
        expected_status="running",
        values={
            "completed_experiments": completed_count,
            "metadata": metadata,
            "status": "analysing",
            "next_action": "designing_followup",
            "stop_reason": None,
        },
    )


def _queue_auto_followup(
    db,
    campaign: dict,
    persisted: dict,
) -> bool:
    """
    Automatically approve and queue a validated follow-up.

    The original human approval authorizes bounded Auto-mode
    follow-ups. This function is only used after deterministic
    validation and campaign integrity checks have passed.
    """

    campaign_id = str(campaign["id"])
    ledger_id = str(persisted["ledger_id"])
    run_id = str(persisted["agent_run_id"])

    current = get_campaign(db, campaign_id)

    if current.get("status") != "proposing_next":
        logger.warning(
            "Auto follow-up not queued because campaign status is %s",
            current.get("status"),
        )
        return False

    ledger_claim = (
        db.table("research_ledger")
        .update({
            "approval_status": "approved",
            "updated_at": _now(),
        })
        .eq("id", ledger_id)
        .eq("approval_status", "pending")
        .select("id")
        .execute()
    )

    if not ledger_claim.data:
        logger.warning(
            "Auto follow-up ledger was already processed: %s",
            ledger_id,
        )
        return False

    run_claim = (
        db.table("agent_runs")
        .update({
            "status": "pending",
            "current_step": "auto_approved_campaign_followup",
            "updated_at": _now(),
        })
        .eq("id", run_id)
        .eq("status", "awaiting_approval")
        .select("id")
        .execute()
    )

    if not run_claim.data:

        db.table("research_ledger").update({
            "approval_status": "pending",
            "updated_at": _now(),
        }).eq("id", ledger_id).eq(
            "approval_status",
            "approved",
        ).execute()

        raise RuntimeError(
            "Could not queue the automatically approved campaign run."
        )

    update_campaign(
        db,
        campaign_id,
        expected_status="proposing_next",
        values={
            "status": "running",
            "next_action": "executing_followup",
        },
    )

    threading.Thread(
        target=_execute_approved_research,
        args=(
            str(campaign["session_id"]),
            ledger_id,
            run_id,
        ),
        daemon=True,
        name=f"campaign-auto-{run_id}",
    ).start()

    return True



def _process_campaign_after_completion(
    session_id: str,
    campaign_id: str,
) -> None:
    """
    Progress a campaign only when the structured interpretation
    explicitly recommends a controlled follow-up.
    """

    db = _db()

    try:
        campaign = get_campaign(db, campaign_id)

        if campaign.get("status") in {
            "completed",
            "stopped",
            "failed",
        }:
            return

        if campaign.get("status") != "analysing":
            return

        completed = int(
            campaign.get("completed_experiments", 0)
        )

        current_ledger_id = campaign.get("current_ledger_id")

        if not current_ledger_id:
            raise RuntimeError(
                "Campaign has no current ledger entry."
            )

        previous_ledger = _get_ledger_entry(
            db,
            session_id,
            str(current_ledger_id),
        )

        if previous_ledger.get("status") != "completed":
            raise RuntimeError(
                "Campaign's current experiment is not completed."
            )

        evidence_summary = (
            previous_ledger.get("evidence_summary") or {}
        )

        interpretation = evidence_summary.get("interpretation")

        recommendation = (
            interpretation.get("next_step")
            if isinstance(interpretation, dict)
            else None
        )

        # ------------------------------------------------------
        # SCIENTIFIC GATE — BEFORE DESIGNER INVOCATION
        # ------------------------------------------------------

        gate = decide_campaign_next_step(
            campaign,
            recommendation=recommendation,
            evidence_summary=evidence_summary,
            proposed_status=None,
            completed_experiments=completed,
        )

        gate_action = gate["action"]

        if gate_action in {"stop", "complete", "pause"}:
            update_campaign(
                db,
                campaign_id,
                expected_status="analysing",
                values={
                    "status": gate["campaign_status"],
                    "next_action": (
                        "none"
                        if gate_action in {"stop", "complete"}
                        else "manual_review"
                    ),
                    "stop_reason": gate["reason"],
                },
            )
            return

        if gate_action != "design_follow_up":
            raise RuntimeError(
                f"Unexpected scientific gate action: {gate_action!r}"
            )

        # ------------------------------------------------------
        # DESIGN — ONLY AFTER SCIENTIFIC AUTHORISATION
        # ------------------------------------------------------

        designer_result = build_followup_design(
            session_id=session_id,
            campaign=campaign,
            previous_ledger=previous_ledger,
            recommendation=recommendation,
        )

        # ------------------------------------------------------
        # FINAL POLICY — DESIGNER STATUS + SCIENTIFIC GATE
        # ------------------------------------------------------

        decision = decide_campaign_next_step(
            campaign,
            recommendation=recommendation,
            evidence_summary=evidence_summary,
            proposed_status=designer_result["status"],
            completed_experiments=completed,
        )
        action = decision["action"]

        if action == "stop":
            if decision["campaign_status"] != campaign.get("status"):
                update_campaign(
                    db,
                    campaign_id,
                    expected_status="analysing",
                    values={
                        "status": decision["campaign_status"],
                        "next_action": "none",
                        "stop_reason": decision["reason"],
                    },
                )
            return

        if action == "complete":
            update_campaign(
                db,
                campaign_id,
                expected_status="analysing",
                values={
                    "status": "completed",
                    "next_action": "none",
                    "stop_reason": decision["reason"],
                },
            )
            return

        if action == "pause":
            update_campaign(
                db,
                campaign_id,
                expected_status="analysing",
                values={
                    "status": "paused",
                    "next_action": "manual_review",
                    "stop_reason": decision["reason"],
                },
            )
            return

        if action not in {
            "auto_queue",
            "awaiting_human_approval",
        }:
            raise RuntimeError(
                f"Unknown campaign action: {action}"
            )

        # ------------------------------------------------------
        # PERSIST THE VALIDATED FOLLOW-UP
        # ------------------------------------------------------

        update_campaign(
            db,
            campaign_id,
            expected_status="analysing",
            values={
                "status": "proposing_next",
                "next_action": "persisting_followup",
            },
        )

        persisted = persist_campaign_followup_proposal(
            db=db,
            campaign_id=campaign_id,
            designer_result=designer_result,
        )

        if action == "auto_queue":
            updated_campaign = get_campaign(
                db,
                campaign_id,
            )

            queued = _queue_auto_followup(
                db,
                updated_campaign,
                persisted,
            )

            if not queued:
                logger.warning(
                    "Auto campaign follow-up was not queued: %s",
                    campaign_id,
                )

            return

        # Semi-auto: persist and wait for explicit human approval.
        update_campaign(
            db,
            campaign_id,
            expected_status="proposing_next",
            values={
                "status": "proposing_next",
                "next_action": "awaiting_human_approval",
            },
        )

        db.table("chat_messages").insert({
            "session_id": session_id,
            "role": "assistant",
            "content": (
                "The previous campaign experiment has completed. "
                "The evidence interpretation supports a controlled "
                "follow-up proposal, which is ready for your review.\n\n"
                f"Research question: "
                f"{persisted['proposal']['research_question']}\n\n"
                f"Hypothesis: "
                f"{persisted['proposal']['hypothesis']}\n\n"
                "This experiment has not been executed. "
                "Your approval is required."
            ),
            "metadata": {
                "workflow_status": "proposal_saved",
                "campaign_id": campaign_id,
                "ledger_id": persisted["ledger_id"],
                "agent_run_id": persisted["agent_run_id"],
                "trial_number": persisted["trial_number"],
                "campaign_mode": "semi_auto",
                "scientific_recommendation": recommendation,
            },
        }).execute()

    except Exception as exc:
        logger.exception(
            "Campaign progression failed: %s",
            campaign_id,
        )

        try:
            current = get_campaign(
                db,
                campaign_id,
            )

            if current.get("status") not in {
                "completed",
                "stopped",
                "failed",
            }:
                update_campaign(
                    db,
                    campaign_id,
                    values={
                        "status": "paused",
                        "next_action": "manual_review",
                        "stop_reason": str(exc)[:1000],
                    },
                )

        except Exception:
            logger.exception(
                "Could not persist campaign progression failure."
            )


def _campaign_stop_requested(
    db,
    campaign_id: str | None,
) -> bool:
    if not campaign_id:
        return False

    campaign = get_campaign(
        db,
        campaign_id,
    )

    return campaign.get("status") == "stopped"


# ============================================================
# APPROVED RESEARCH EXECUTION
# ============================================================


def _execute_approved_research(
    session_id: str,
    ledger_id: str,
    run_id: str,
) -> None:
    """
    Execute an approved proposal.

    Python research executor = source of truth.
    GitHub = canonical experiment storage.
    Supabase = workflow and campaign state.
    The shared job store = live per-run progress for SSE.
    """

    db = _db()

    # Atomic execution claim.
    claim = (
        db.table("agent_runs")
        .update({
            "status": "running",
            "current_step": "executing_research",
            "updated_at": _now(),
        })
        .eq("id", run_id)
        .eq("status", "pending")
        .select("id")
        .execute()
    )

    if not claim.data:
        return

    job_store.create(job_id=run_id)

    job_store.update(
        run_id,
        status=JobStatus.RUNNING,
        progress=0,
        stage="Starting approved research",
    )

    campaign_id = None

    def update_run_progress(
        progress: int,
        stage: str,
    ) -> None:
        job_store.update(
            run_id,
            status=JobStatus.RUNNING,
            progress=progress,
            stage=stage,
        )

    def update_run_stage(
        progress: int,
        stage: str,
        current_step: str,
    ) -> None:
        job_store.update(
            run_id,
            status=JobStatus.RUNNING,
            progress=progress,
            stage=stage,
        )

        db.table("agent_runs").update({
            "current_step": current_step,
            "updated_at": _now(),
        }).eq("id", run_id).execute()

    try:
        ledger = _get_ledger_entry(
            db,
            session_id,
            ledger_id,
        )

        if ledger.get("approval_status") != "approved":
            raise RuntimeError(
                "Research proposal is not approved."
            )

        campaign_id = ledger.get("campaign_id")

        proposal = ledger["proposal"]

        research_request = ResearchRequest.model_validate(
            proposal["research_request"]
        )

        update_run_stage(
            1,
            "Preparing deterministic research execution",
            "executing_research",
        )

        result = execute_research(
            research_request,
            repository=ResearchDataRepository(),
            progress_callback=update_run_progress,
            cancel_check=lambda: _campaign_stop_requested(
                db,
                campaign_id,
            ),
        )

        result["research_config"]["research_question"] = (
            proposal["research_question"]
        )

        result["research_config"]["hypothesis"] = (
            proposal["hypothesis"]
        )

        result["research_config"]["experiment_type"] = (
            proposal["experiment_type"]
        )

        update_run_stage(
            92,
            "Saving experiment to GitHub",
            "saving_experiment_to_github",
        )

        if _campaign_stop_requested(db, campaign_id):
            raise ResearchCancelled("Campaign stopped by user.")

        saved = save_experiment(
            SaveExperimentRequest(
                research_result=result,
                name=proposal["research_question"][:120],
                notes=(
                    "Created by AI Research Assistant "
                    "after explicit approval."
                ),
                parent_experiment_id=proposal.get(
                    "parent_experiment_id"
                ),
                source_agent_run_id=run_id,
            )
        )

        evidence = _compact_evidence(result)

        update_run_stage(
            96,
            "Interpreting experiment results",
            "interpreting_results",
        )

        interpretation = None
        interpretation_usage = {}

        try:
            interpretation, interpretation_usage = (
                _interpret_evidence_with_evidence_driven_recommendation(
                    evidence,
                    research_request,
                )
            )

        except Exception:
            logger.exception(
                "AI interpretation failed for run %s",
                run_id,
            )

            interpretation = (
                "The experiment completed and its results were saved. "
                "AI interpretation was unavailable; inspect the recorded "
                "metrics directly."
            )

        evidence["experiment_id"] = saved["experiment_id"]
        evidence["commit_sha"] = saved["commit_sha"]
        evidence["interpretation"] = interpretation

        db.table("research_ledger").update({
            "status": "completed",
            "evidence_summary": evidence,
            "decision": {
                "execution_status": "completed",
                "experiment_id": saved["experiment_id"],
                "commit_sha": saved["commit_sha"],
            },
            "github_experiment_id": saved["experiment_id"],
            "github_commit_sha": saved["commit_sha"],
            "updated_at": _now(),
        }).eq("id", ledger_id).execute()

        db.table("agent_runs").update({
            "status": "completed",
            "current_step": "completed",
            "output_data": {
                "experiment_id": saved["experiment_id"],
                "commit_sha": saved["commit_sha"],
                "evidence": evidence,
                "interpretation_usage": interpretation_usage,
            },
            "completed_at": _now(),
            "updated_at": _now(),
        }).eq("id", run_id).execute()

        job_store.update(
            run_id,
            status=JobStatus.COMPLETED,
            progress=100,
            stage="Experiment completed",
            result={
                "experiment_id": saved["experiment_id"],
                "commit_sha": saved["commit_sha"],
                "evidence": evidence,
            },
        )

        db.table("chat_messages").insert({
            "session_id": session_id,
            "role": "assistant",
            "content": (
                f"Research experiment completed: "
                f"{saved['experiment_id']}\n\n"
                f"{interpretation}"
            ),
            "metadata": {
                "agent_run_id": run_id,
                "ledger_id": ledger_id,
                "experiment_id": saved["experiment_id"],
                "commit_sha": saved["commit_sha"],
                "campaign_id": campaign_id,
            },
        }).execute()

        db.table("chat_sessions").update({
            "updated_at": _now(),
        }).eq("id", session_id).execute()

        # Campaign progression is isolated from successful
        # experiment persistence.
        if campaign_id:
            try:
                campaign = get_campaign(
                    db,
                    campaign_id,
                )

                if campaign.get("status") == "running":
                    campaign = _complete_campaign(
                        db,
                        campaign,
                        ledger_id,
                    )

                if campaign.get("status") == "analysing":
                    _process_campaign_after_completion(
                        session_id,
                        campaign_id,
                    )

            except Exception:
                logger.exception(
                    "Experiment completed, but campaign progression "
                    "could not be completed. Campaign: %s",
                    campaign_id,
                )

    except ResearchCancelled as exc:
        logger.info(
            "Approved research run cancelled by user: %s",
            run_id,
        )

        _mark_research_cancelled(
            db,
            run_id,
            ledger_id,
            str(exc),
        )

    except Exception as exc:
        logger.exception(
            "Approved research execution failed: %s",
            run_id,
        )

        try:
            db.table("agent_runs").update({
                "status": "failed",
                "current_step": "failed",
                "error_message": str(exc)[:2000],
                "completed_at": _now(),
                "updated_at": _now(),
            }).eq("id", run_id).execute()

            db.table("research_ledger").update({
                "status": "failed",
                "decision": {
                    "execution_status": "failed",
                    "error": str(exc)[:1000],
                },
                "updated_at": _now(),
            }).eq("id", ledger_id).execute()

            if campaign_id:
                _set_campaign_failure(
                    db,
                    campaign_id,
                    str(exc),
                )

        except Exception:
            logger.exception(
                "Could not persist execution failure."
            )

        finally:
            job_store.update(
                run_id,
                status=JobStatus.FAILED,
                progress=100,
                stage="Research execution failed",
                error=str(exc),
            )



# ============================================================
# AUTO CAMPAIGN PROGRESS STREAM
# ============================================================

@router.get(
    "/sessions/{session_id}/campaigns/{campaign_id}/stream"
)
async def stream_auto_campaign_progress(
    session_id: UUID,
    campaign_id: UUID,
):
    """
    Stream campaign-level progress for Auto mode.

    This is intentionally different from the per-run Research
    Cockpit stream. It tracks the entire bounded campaign.
    """

    _get_session(session_id)

    db = _db()

    try:
        campaign = get_campaign(
            db,
            campaign_id,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=404,
            detail="Research campaign not found.",
        ) from exc

    if str(campaign.get("session_id")) != str(session_id):
        raise HTTPException(
            status_code=404,
            detail="Research campaign not found.",
        )

    if campaign.get("mode") != "auto":
        raise HTTPException(
            status_code=400,
            detail=(
                "Campaign-level progress streaming is only "
                "available for Auto mode."
            ),
        )

    async def event_stream():
        last_payload = None

        while True:
            try:
                current = get_campaign(
                    db,
                    campaign_id,
                )

                completed = int(
                    current.get("completed_experiments") or 0
                )

                maximum = max(
                    1,
                    int(current.get("max_experiments") or 3),
                )

                current_ledger_id = current.get(
                    "current_ledger_id"
                )

                run_id = None
                ledger_status = None
                run_status = None
                current_step = None
                experiment_progress = 0
                experiment_stage = "Waiting for experiment"

                if current_ledger_id:
                    ledger_response = (
                        db.table("research_ledger")
                        .select(
                            "id,status,trial_number,agent_run_id"
                        )
                        .eq("id", str(current_ledger_id))
                        .eq("session_id", str(session_id))
                        .limit(1)
                        .execute()
                    )

                    ledger_rows = ledger_response.data or []

                    if ledger_rows:
                        ledger = ledger_rows[0]

                        run_id = ledger.get("agent_run_id")
                        ledger_status = ledger.get("status")

                        if ledger_status == "completed":
                            experiment_progress = 100
                            experiment_stage = "Experiment completed"

                        elif ledger_status == "failed":
                            experiment_progress = 100
                            experiment_stage = "Experiment failed"

                if run_id:
                    run_response = (
                        db.table("agent_runs")
                        .select("id,status,current_step")
                        .eq("id", str(run_id))
                        .eq("session_id", str(session_id))
                        .limit(1)
                        .execute()
                    )

                    run_rows = run_response.data or []

                    if run_rows:
                        run_status = run_rows[0].get("status")
                        current_step = run_rows[0].get("current_step")

                    progress_job = job_store.get(str(run_id))

                    if progress_job is not None:
                        experiment_progress = progress_job.progress
                        experiment_stage = progress_job.stage

                        if progress_job.status == JobStatus.COMPLETED:
                            experiment_progress = 100

                        elif progress_job.status == JobStatus.FAILED:
                            experiment_progress = 100

                    elif current_step:
                        # Fallback after a process restart, before the
                        # recovered worker recreates the in-memory job.
                        fallback_stages = {
                            "queued_for_execution": (
                                0,
                                "Queued for execution",
                            ),
                            "recovered_approved_proposal": (
                                0,
                                "Recovering approved proposal",
                            ),
                            "recovered_after_restart": (
                                0,
                                "Recovering interrupted execution",
                            ),
                            "executing_research": (
                                5,
                                "Executing deterministic research",
                            ),
                            "saving_experiment_to_github": (
                                92,
                                "Saving experiment to GitHub",
                            ),
                            "interpreting_results": (
                                96,
                                "Interpreting experiment results",
                            ),
                            "completed": (
                                100,
                                "Experiment completed",
                            ),
                            "failed": (
                                100,
                                "Experiment failed",
                            ),
                        }

                        (
                            experiment_progress,
                            experiment_stage,
                        ) = fallback_stages.get(
                            current_step,
                            (
                                experiment_progress,
                                current_step.replace("_", " ").title(),
                            ),
                        )

                status = current.get("status")
                next_action = current.get("next_action")

                # Campaign progress is a weighted combination of
                # completed experiments and the active experiment.
                # It is an estimate of campaign completion, not a
                # prediction of elapsed execution time.
                campaign_progress = (
                    (
                        completed
                        + (
                            experiment_progress / 100
                            if status == "running"
                            else 0
                        )
                    )
                    / maximum
                ) * 100

                campaign_progress = round(
                    min(100, campaign_progress),
                    1,
                )

                if status == "analysing":
                    campaign_stage = "Analysing completed experiment"

                elif status == "proposing_next":
                    campaign_stage = "Designing next experiment"

                elif status == "awaiting_approval":
                    campaign_stage = "Waiting for initial approval"

                elif status == "running":
                    campaign_stage = experiment_stage

                elif status == "completed":
                    campaign_stage = "Campaign completed"

                elif status == "failed":
                    campaign_stage = "Campaign failed"

                elif status == "stopped":
                    campaign_stage = "Campaign stopped"

                elif status == "paused":
                    campaign_stage = "Campaign paused"

                else:
                    campaign_stage = str(status or "Campaign status unknown")

                payload = {
                    "campaign_id": str(campaign_id),
                    "mode": "auto",
                    "status": status,
                    "campaign_progress": campaign_progress,
                    "completed_experiments": completed,
                    "max_experiments": maximum,
                    "current_iteration": current.get(
                        "current_iteration"
                    ),
                    "current_experiment_progress": int(
                        experiment_progress
                    ),
                    "current_experiment_stage": experiment_stage,
                    "campaign_stage": campaign_stage,
                    "next_action": next_action,
                    "run_id": str(run_id) if run_id else None,
                    "run_status": run_status,
                    "updated_at": current.get("updated_at"),
                }

                payload_json = json.dumps(
                    payload,
                    default=str,
                )

                if payload_json != last_payload:
                    yield (
                        "event: campaign_progress\n"
                        f"data: {payload_json}\n\n"
                    )
                    last_payload = payload_json

                if status in {
                    "completed",
                    "failed",
                    "stopped",
                    "paused",
                }:
                    break

            except Exception:
                logger.exception(
                    "Auto campaign SSE update failed: %s",
                    campaign_id,
                )

                error_payload = json.dumps({
                    "campaign_id": str(campaign_id),
                    "error": "Could not refresh campaign progress.",
                })

                yield (
                    "event: error\n"
                    f"data: {error_payload}\n\n"
                )

            await asyncio.sleep(0.5)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ============================================================
# STOP RESEARCH CAMPAIGN
# ============================================================

@router.post(
    "/sessions/{session_id}/campaigns/{campaign_id}/stop"
)
def stop_research_campaign(
    session_id: UUID,
    campaign_id: UUID,
) -> dict:

    _get_session(session_id)

    db = _db()

    try:
        campaign = get_campaign(
            db,
            campaign_id,
        )
    except LookupError as exc:
        raise HTTPException(
            status_code=404,
            detail="Research campaign not found.",
        ) from exc

    if str(campaign.get("session_id")) != str(session_id):
        raise HTTPException(
            status_code=404,
            detail="Research campaign not found.",
        )

    current_status = campaign.get("status")

    # Idempotent response for an already stopped campaign.
    if current_status == "stopped":
        return {
            "success": True,
            "status": "stopped",
            "message": "Campaign is already stopped.",
            "execution_in_progress": False,
        }

    if current_status in {"completed", "failed"}:
        raise HTTPException(
            status_code=409,
            detail=f"Campaign is already {current_status}.",
        )

    try:
        update_campaign(
            db,
            campaign_id,
            expected_status=current_status,
            values={
                "status": "stopped",
                "next_action": "none",
                "stop_reason": "Stopped by user.",
            },
        )

    except RuntimeError as exc:
        # Another worker may have changed the campaign concurrently.
        latest = get_campaign(
            db,
            campaign_id,
        )

        if latest.get("status") == "stopped":
            return {
                "success": True,
                "status": "stopped",
                "message": "Campaign is already stopped.",
                "execution_in_progress": False,
            }

        raise HTTPException(
            status_code=409,
            detail=(
                "Campaign state changed while stopping it. "
                "Refresh the campaign and try again."
            ),
        ) from exc

    execution_in_progress = current_status == "running"

    return {
        "success": True,
        "status": "stopped",
        "execution_in_progress": execution_in_progress,
        "message": (
            "Stop requested. The current research operation "
            "will finish safely before execution stops."
            if execution_in_progress
            else "Campaign stopped."
        ),
    }


# ============================================================
# APPROVAL
# ============================================================

@router.post(
    "/sessions/{session_id}/ledger/{ledger_id}/approve"
)
def approve_proposal(
    session_id: UUID,
    ledger_id: UUID,
    background_tasks: BackgroundTasks,
    request: ApprovalRequest,
) -> dict:

    _get_session(session_id)

    db = _db()

    ledger = _get_ledger_entry(
        db,
        str(session_id),
        str(ledger_id),
    )

    if ledger.get("approval_status") != "pending":
        raise HTTPException(
            status_code=409,
            detail=(
                "This proposal has already been approved or rejected."
            ),
        )

    proposal_request = ResearchRequest.model_validate(
        ledger["proposal"]["research_request"]
    )

    development_only = (
        proposal_request.validation_start is None
        or proposal_request.holdout_start is None
    )

    if (
        development_only
        and not request.acknowledge_development_only
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "This proposal has no complete validation and holdout "
                "stages. Explicitly acknowledge development-only "
                "execution to proceed."
            ),
        )

    campaign = _get_campaign_for_ledger(
        db,
        ledger,
    )

    # Only an active campaign may approve a campaign proposal.
    if campaign:

        if campaign.get("status") in {
            "completed",
            "stopped",
            "failed",
        }:
            raise HTTPException(
                status_code=409,
                detail="This research campaign is no longer active.",
            )

        if campaign.get("status") not in {
            "awaiting_approval",
            "proposing_next",
        }:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Campaign is not currently awaiting approval."
                ),
            )

    # Claim approval.
    claimed = (
        db.table("research_ledger")
        .update({
            "approval_status": "approved",
            "updated_at": _now(),
        })
        .eq("id", str(ledger_id))
        .eq("session_id", str(session_id))
        .eq("approval_status", "pending")
        .select("*")
        .execute()
    )

    if not claimed.data:
        raise HTTPException(
            status_code=409,
            detail="Proposal approval was already processed.",
        )

    run_id = ledger["agent_run_id"]

    queued = (
        db.table("agent_runs")
        .update({
            "status": "pending",
            "current_step": "queued_for_execution",
            "updated_at": _now(),
        })
        .eq("id", run_id)
        .eq("status", "awaiting_approval")
        .select("id")
        .execute()
    )

    if not queued.data:

        db.table("research_ledger").update({
            "approval_status": "pending",
            "updated_at": _now(),
        }).eq(
            "id",
            str(ledger_id),
        ).eq(
            "approval_status",
            "approved",
        ).execute()

        raise HTTPException(
            status_code=409,
            detail=(
                "Could not queue this approved research run."
            ),
        )

    # Initial approval starts the campaign.
    # Semi-auto follow-ups also start the next run here.
    if campaign:

        try:

            update_campaign(
                db,
                campaign["id"],
                expected_status=campaign["status"],
                values={
                    "status": "running",
                    "next_action": "executing_experiment",
                },
            )

        except Exception as exc:

            # Roll back approval and queue state if campaign transition
            # fails. This prevents an approved run from being stranded.
            db.table("agent_runs").update({
                "status": "awaiting_approval",
                "current_step": "awaiting_human_approval",
                "updated_at": _now(),
            }).eq("id", run_id).eq(
                "status",
                "pending",
            ).execute()

            db.table("research_ledger").update({
                "approval_status": "pending",
                "updated_at": _now(),
            }).eq("id", str(ledger_id)).eq(
                "approval_status",
                "approved",
            ).execute()

            raise HTTPException(
                status_code=409,
                detail=(
                    "Approval could not transition the campaign. "
                    "Please retry."
                ),
            ) from exc

    background_tasks.add_task(
        _execute_approved_research,
        str(session_id),
        str(ledger_id),
        run_id,
    )

    return {
        "success": True,
        "status": "approved",
        "execution_status": "queued",
        "agent_run_id": run_id,
        "ledger_id": str(ledger_id),
        "campaign_id": (
            str(campaign["id"])
            if campaign
            else None
        ),
        "development_only": development_only,
    }


# ============================================================
# REJECTION
# ============================================================

@router.post(
    "/sessions/{session_id}/ledger/{ledger_id}/reject"
)
def reject_proposal(
    session_id: UUID,
    ledger_id: UUID,
    request: RejectionRequest,
) -> dict:

    _get_session(session_id)

    db = _db()

    ledger = _get_ledger_entry(
        db,
        str(session_id),
        str(ledger_id),
    )

    result = (
        db.table("research_ledger")
        .update({
            "approval_status": "rejected",
            "status": "rejected",
            "decision": {
                "reason": request.reason,
                "decided_at": _now(),
            },
            "updated_at": _now(),
        })
        .eq("id", str(ledger_id))
        .eq("session_id", str(session_id))
        .eq("approval_status", "pending")
        .select("*")
        .execute()
    )

    if not result.data:
        raise HTTPException(
            status_code=409,
            detail="Proposal approval was already processed.",
        )

    db.table("agent_runs").update({
        "status": "cancelled",
        "current_step": "rejected_by_user",
        "completed_at": _now(),
        "updated_at": _now(),
    }).eq(
        "id",
        result.data[0]["agent_run_id"],
    ).execute()

    campaign = _get_campaign_for_ledger(
        db,
        ledger,
    )

    if campaign:

        trial_number = int(
            ledger.get("trial_number") or 1
        )

        # Rejecting the first proposal stops the campaign.
        # Rejecting a later proposal pauses it so the user can
        # decide whether to clarify or stop.
        if trial_number == 1:

            update_campaign(
                db,
                campaign["id"],
                values={
                    "status": "stopped",
                    "next_action": "none",
                    "stop_reason": (
                        "Initial campaign proposal rejected by user."
                    ),
                },
            )

        else:

            update_campaign(
                db,
                campaign["id"],
                values={
                    "status": "paused",
                    "next_action": "awaiting_user_decision",
                    "stop_reason": (
                        "Campaign follow-up proposal rejected by user."
                    ),
                },
            )

    return {
        "success": True,
        "status": "rejected",
        "ledger_id": str(ledger_id),
        "campaign_id": (
            str(campaign["id"])
            if campaign
            else None
        ),
    }


# ============================================================
# AGENT RUN STATUS
# ============================================================

@router.get(
    "/sessions/{session_id}/runs/{run_id}"
)
def get_agent_run(
    session_id: UUID,
    run_id: UUID,
) -> dict:

    _get_session(session_id)

    db = _db()

    response = (
        db.table("agent_runs")
        .select("*")
        .eq("id", str(run_id))
        .eq("session_id", str(session_id))
        .limit(1)
        .execute()
    )

    rows = response.data or []

    if not rows:
        raise HTTPException(
            status_code=404,
            detail="Agent run not found.",
        )

    ledger_response = (
        db.table("research_ledger")
        .select(
            "id,status,approval_status,decision,campaign_id,trial_number"
        )
        .eq("agent_run_id", str(run_id))
        .eq("session_id", str(session_id))
        .limit(1)
        .execute()
    )

    ledger_rows = ledger_response.data or []
    ledger = ledger_rows[0] if ledger_rows else None

    campaign = None

    if ledger and ledger.get("campaign_id"):
        try:
            campaign = get_campaign(
                db,
                ledger["campaign_id"],
            )
        except Exception:
            logger.exception(
                "Could not load campaign for run %s",
                run_id,
            )

    return {
        "success": True,
        "run": rows[0],
        "proposal": (
            {
                "ledger_id": ledger.get("id"),
                "status": ledger.get("status"),
                "approval_status": ledger.get("approval_status"),
                "decision": ledger.get("decision") or {},
                "campaign_id": ledger.get("campaign_id"),
                "trial_number": ledger.get("trial_number"),
            }
            if ledger
            else None
        ),
        "campaign": campaign,
    }


# ============================================================
# RECOVERY AFTER RESTART
# ============================================================


# Author: Mohak
# Date: 30 November 2026

def _resume_campaign_progression() -> int:
    """
    Recover campaign progression after an application restart.

    Reconciles completed experiments whose campaign counter was not
    updated, resumes analysis, and safely handles interrupted
    automatic follow-up queueing.
    """

    db = _db()
    recovered = 0

    try:
        response = (
            db.table("research_campaigns")
            .select("*")
            .in_(
                "status",
                ["running", "analysing", "proposing_next"],
            )
            .execute()
        )
        campaigns = response.data or []

    except Exception:
        logger.exception(
            "Could not load campaigns for recovery."
        )
        return 0

    for campaign in campaigns:
        campaign_id = str(campaign["id"])
        session_id = str(campaign["session_id"])
        status = campaign.get("status")

        try:
            current_ledger_id = campaign.get("current_ledger_id")

            if not current_ledger_id:
                logger.error(
                    "Campaign %s has no current ledger.",
                    campaign_id,
                )
                continue

            ledger = _get_ledger_entry(
                db,
                session_id,
                str(current_ledger_id),
            )

            run_id = ledger.get("agent_run_id")

            if not run_id:
                logger.error(
                    "Campaign %s current ledger has no agent run.",
                    campaign_id,
                )
                continue

            run_response = (
                db.table("agent_runs")
                .select("id,status")
                .eq("id", str(run_id))
                .eq("session_id", session_id)
                .limit(1)
                .execute()
            )

            runs = run_response.data or []

            if not runs:
                logger.error(
                    "Campaign %s has no matching agent run.",
                    campaign_id,
                )
                continue

            run_status = runs[0].get("status")
            ledger_status = ledger.get("status")

            # Reconcile a completed experiment whose campaign
            # transition was interrupted by an application restart.
            if (
                status == "running"
                and ledger_status == "completed"
                and run_status == "completed"
            ):
                campaign = _complete_campaign(
                    db,
                    campaign,
                    str(current_ledger_id),
                )

                if campaign.get("status") == "analysing":
                    threading.Thread(
                        target=_process_campaign_after_completion,
                        args=(session_id, campaign_id),
                        daemon=True,
                        name=f"campaign-resume-{campaign_id}",
                    ).start()

                    recovered += 1

                continue

            # An analysing campaign is ready for follow-up design.
            if status == "analysing":
                threading.Thread(
                    target=_process_campaign_after_completion,
                    args=(session_id, campaign_id),
                    daemon=True,
                    name=f"campaign-resume-{campaign_id}",
                ).start()

                recovered += 1
                continue

            # A follow-up may have been persisted before the
            # automatic approval/queue operation was interrupted.
            if (
                status == "proposing_next"
                and campaign.get("mode") == "auto"
                and campaign.get("next_action")
                in {
                    "persisting_followup",
                    "executing_followup",
                }
            ):
                expected_trial = (
                    int(campaign.get("completed_experiments") or 0)
                    + 1
                )

                current_trial = int(
                    ledger.get("trial_number") or 0
                )

                # If the current ledger is still the completed
                # parent, the next proposal was not safely persisted.
                # Do not queue the old experiment again.
                if current_trial < expected_trial:
                    update_campaign(
                        db,
                        campaign_id,
                        expected_status="proposing_next",
                        values={
                            "status": "paused",
                            "next_action": "manual_review",
                            "stop_reason": (
                                "Application restarted while the next "
                                "follow-up proposal was being persisted. "
                                "Manual review is required."
                            ),
                        },
                    )
                    recovered += 1
                    continue

                if (
                    ledger.get("approval_status") == "pending"
                    and run_status == "awaiting_approval"
                ):
                    persisted = {
                        "ledger_id": str(current_ledger_id),
                        "agent_run_id": str(run_id),
                    }

                    threading.Thread(
                        target=_recover_auto_followup,
                        args=(campaign_id, persisted),
                        daemon=True,
                        name=f"campaign-auto-recovery-{campaign_id}",
                    ).start()

                    recovered += 1
                    continue

                # Already approved or partially queued: do not
                # reverse state blindly. Require explicit review.
                if (
                    ledger.get("approval_status") == "approved"
                    or run_status in {"pending", "running"}
                ):
                    logger.warning(
                        "Campaign %s has an interrupted auto-queue "
                        "transition. Run status=%s, approval=%s.",
                        campaign_id,
                        run_status,
                        ledger.get("approval_status"),
                    )

        except Exception:
            logger.exception(
                "Campaign recovery failed: %s",
                campaign_id,
            )

    return recovered


def _recover_auto_followup(
    campaign_id: str,
    persisted: dict,
) -> None:
    """Resume automatic approval of an already persisted follow-up."""

    db = _db()

    try:

        campaign = get_campaign(
            db,
            campaign_id,
        )

        if campaign.get("status") != "proposing_next":
            return

        _queue_auto_followup(
            db,
            campaign,
            persisted,
        )

    except Exception:

        logger.exception(
            "Could not recover automatic campaign follow-up: %s",
            campaign_id,
        )


def resume_interrupted_runs() -> int:
    """
    Recover approved research runs after application restart.

    Handles:
    - Approved ledger but run not yet queued.
    - Queued run whose worker never started.
    - Interrupted running worker.
    - Campaign progression interrupted after experiment completion.

    The worker's conditional pending -> running transition remains
    the final execution claim.
    """

    db = _db()

    response = (
        db.table("research_ledger")
        .select(
            "id,session_id,agent_run_id,approval_status,status"
        )
        .eq("approval_status", "approved")
        .execute()
    )

    recovered = 0

    for ledger in response.data or []:

        run_id = ledger.get("agent_run_id")
        session_id = ledger.get("session_id")
        ledger_id = ledger.get("id")

        if not run_id or not session_id or not ledger_id:

            logger.error(
                "Approved ledger has incomplete identifiers: %s",
                ledger_id,
            )

            continue

        run_response = (
            db.table("agent_runs")
            .select("id,status")
            .eq("id", run_id)
            .eq("session_id", session_id)
            .limit(1)
            .execute()
        )

        runs = run_response.data or []

        if not runs:

            logger.error(
                "Approved ledger %s has no matching run %s.",
                ledger_id,
                run_id,
            )

            continue

        run_status = runs[0].get("status")

        if run_status == "awaiting_approval":

            transition = (
                db.table("agent_runs")
                .update({
                    "status": "pending",
                    "current_step": "recovered_approved_proposal",
                    "updated_at": _now(),
                })
                .eq("id", run_id)
                .eq("session_id", session_id)
                .eq("status", "awaiting_approval")
                .select("id")
                .execute()
            )

            if not transition.data:
                continue

        elif run_status == "running":

            transition = (
                db.table("agent_runs")
                .update({
                    "status": "pending",
                    "current_step": "recovered_after_restart",
                    "updated_at": _now(),
                })
                .eq("id", run_id)
                .eq("session_id", session_id)
                .eq("status", "running")
                .select("id")
                .execute()
            )

            if not transition.data:
                continue

        elif run_status != "pending":

            continue

        threading.Thread(
            target=_execute_approved_research,
            args=(
                session_id,
                ledger_id,
                run_id,
            ),
            daemon=True,
            name=f"research-recovery-{run_id}",
        ).start()

        recovered += 1

    # Also recover campaigns whose progression was interrupted.
    recovered_campaigns = _resume_campaign_progression()

    logger.info(
        "Recovered %s approved runs and %s campaign workflows.",
        recovered,
        recovered_campaigns,
    )

    return recovered + recovered_campaigns