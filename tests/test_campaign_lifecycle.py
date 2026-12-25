# -*- coding: utf-8 -*-
"""
Created on Fri Dec 25 14:38:16 2026

@author: mohak

End-to-end campaign lifecycle and follow-up safety tests.
"""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from api.research_assistant import router
from api.research_campaigns import followup


# ============================================================
# COMMON FIXTURES
# ============================================================

def make_evidence():
    return {
        "research_config": {
            "research_question": "Does the original signal persist?",
            "hypothesis": "The original relationship persists.",
        },
        "stages": {
            "development": {
                "summary": {
                    "signal_count": 100,
                },
            },
            "validation": {
                "summary": {
                    "signal_count": 60,
                },
            },
            "final_holdout": {
                "summary": {
                    "signal_count": 40,
                },
            },
        },
    }


def make_recommendation():
    return {
        "action": "follow_up_experiment",
        "title": "Investigate validation consistency",
        "rationale": "The measured evidence supports one controlled test.",
        "research_question": "Does the relationship persist?",
        "hypothesis": "The relationship remains directionally consistent.",
        "single_change": "Add only the specified confirmation condition.",
        "evidence_refs": [
            "stages.development.summary.signal_count",
            "stages.validation.summary.signal_count",
        ],
    }


def make_campaign(mode="semi_auto", status="analysing"):
    return {
        "id": "campaign-1",
        "session_id": "session-1",
        "status": status,
        "mode": mode,
        "completed_experiments": 1,
        "max_experiments": 3,
        "current_ledger_id": "ledger-1",
        "next_action": "analysing",
    }


def make_ledger():
    evidence = make_evidence()

    evidence["interpretation"] = {
        "next_step": make_recommendation(),
    }

    return {
        "id": "ledger-1",
        "session_id": "session-1",
        "status": "completed",
        "approval_status": "approved",
        "evidence_summary": evidence,
        "proposal": {},
        "decision": {
            "experiment_id": "EXP-TEST-001",
        },
    }


PERSISTED_FOLLOWUP = {
    "ledger_id": "ledger-2",
    "agent_run_id": "run-2",
    "trial_number": 2,
    "proposal": {
        "research_question": "Does the relationship persist?",
        "hypothesis": "The relationship remains consistent.",
    },
}


# ============================================================
# SIMPLE DATABASE FAKE
# ============================================================

class FakeQuery:
    def __init__(self, db, table):
        self.db = db
        self.table = table
        self.operation = "select"
        self.payload = None
        self.filters = {}
        self.selected_columns = None

    def insert(self, payload):
        self.operation = "insert"
        self.payload = payload
        return self

    def update(self, payload):
        self.operation = "update"
        self.payload = payload
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def select(self, columns="*"):
        self.selected_columns = columns
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.table, [])

        if self.operation == "insert":
            row = deepcopy(self.payload)
            rows.append(row)
            return SimpleNamespace(data=[row])

        matched = [
            row for row in rows
            if all(
                row.get(key) == value
                for key, value in self.filters.items()
            )
        ]

        if self.operation == "update":
            for row in matched:
                row.update(deepcopy(self.payload))

        if self.selected_columns == "id":
            matched = [
                {"id": row["id"]}
                for row in matched
                if "id" in row
            ]

        return SimpleNamespace(data=matched)


class FakeDB:
    def __init__(self):
        self.tables = {
            "chat_messages": [],
            "research_ledger": [],
            "agent_runs": [],
        }

    def table(self, name):
        return FakeQuery(self, name)


# ============================================================
# CAMPAIGN PROCESSING TEST ENVIRONMENT
# ============================================================

def install_processing_environment(
    monkeypatch,
    campaign=None,
    ledger=None,
    *,
    designer_status="proposal_validated",
    designer_error=None,
):
    campaign = campaign or make_campaign()
    ledger = ledger or make_ledger()

    db = FakeDB()

    calls = {
        "designer": [],
        "persist": [],
        "queue": [],
        "updates": [],
    }

    monkeypatch.setattr(
        router,
        "_db",
        lambda: db,
    )

    monkeypatch.setattr(
        router,
        "get_campaign",
        lambda db_arg, campaign_id: campaign,
    )

    monkeypatch.setattr(
        router,
        "_get_ledger_entry",
        lambda db_arg, session_id, ledger_id: ledger,
    )

    def fake_update_campaign(
        db_arg,
        campaign_id,
        expected_status=None,
        values=None,
    ):
        if (
            expected_status is not None
            and campaign["status"] != expected_status
        ):
            return campaign

        values = values or {}
        campaign.update(values)

        calls["updates"].append({
            "expected_status": expected_status,
            "values": deepcopy(values),
        })

        return campaign

    monkeypatch.setattr(
        router,
        "update_campaign",
        fake_update_campaign,
    )

    def fake_designer(**kwargs):
        calls["designer"].append(kwargs)

        if designer_error is not None:
            raise designer_error

        return {
            "status": designer_status,
            "research_question": "Does the relationship persist?",
            "hypothesis": "The relationship remains consistent.",
        }

    monkeypatch.setattr(
        router,
        "build_followup_design",
        fake_designer,
    )

    def fake_persist(**kwargs):
        calls["persist"].append(kwargs)
        return deepcopy(PERSISTED_FOLLOWUP)

    monkeypatch.setattr(
        router,
        "persist_campaign_followup_proposal",
        fake_persist,
    )

    def fake_queue(db_arg, campaign_arg, persisted):
        calls["queue"].append(persisted)

        campaign.update({
            "status": "running",
            "next_action": "executing_followup",
        })

        return True

    monkeypatch.setattr(
        router,
        "_queue_auto_followup",
        fake_queue,
    )

    return db, campaign, ledger, calls


# ============================================================
# SEMI-AUTO CAMPAIGN
# ============================================================

def test_semi_auto_campaign_persists_and_waits_for_approval(
    monkeypatch,
):
    db, campaign, ledger, calls = install_processing_environment(
        monkeypatch,
        campaign=make_campaign("semi_auto"),
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert len(calls["designer"]) == 1
    assert len(calls["persist"]) == 1

    assert calls["queue"] == []

    assert campaign["status"] == "proposing_next"
    assert campaign["next_action"] == "awaiting_human_approval"

    messages = db.tables["chat_messages"]

    assert len(messages) == 1
    assert messages[0]["role"] == "assistant"

    metadata = messages[0]["metadata"]

    assert metadata["campaign_id"] == "campaign-1"
    assert metadata["ledger_id"] == "ledger-2"
    assert metadata["agent_run_id"] == "run-2"
    assert metadata["campaign_mode"] == "semi_auto"

    assert (
        metadata["scientific_recommendation"]
        == make_recommendation()
    )


# ============================================================
# AUTO CAMPAIGN
# ============================================================

def test_auto_campaign_persists_then_queues_followup(
    monkeypatch,
):
    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        campaign=make_campaign("auto"),
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert len(calls["designer"]) == 1
    assert len(calls["persist"]) == 1
    assert len(calls["queue"]) == 1

    assert campaign["status"] == "running"
    assert campaign["next_action"] == "executing_followup"


# ============================================================
# SCIENTIFIC GATES
# ============================================================

def test_final_holdout_reference_prevents_designer_invocation(
    monkeypatch,
):
    ledger = make_ledger()

    recommendation = ledger["evidence_summary"]["interpretation"]["next_step"]

    recommendation["evidence_refs"] = [
        "stages.development.summary.signal_count",
        "stages.final_holdout.summary.signal_count",
    ]

    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        ledger=ledger,
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert calls["designer"] == []
    assert calls["persist"] == []
    assert calls["queue"] == []

    assert campaign["status"] == "paused"
    assert campaign["next_action"] == "manual_review"


def test_stop_research_never_invokes_designer(monkeypatch):
    ledger = make_ledger()

    recommendation = ledger["evidence_summary"]["interpretation"]["next_step"]

    recommendation["action"] = "stop_research"
    recommendation["evidence_refs"] = []
    recommendation["research_question"] = None
    recommendation["hypothesis"] = None
    recommendation["single_change"] = None

    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        ledger=ledger,
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert calls["designer"] == []
    assert calls["persist"] == []
    assert campaign["status"] == "stopped"


def test_campaign_limit_prevents_another_experiment(monkeypatch):
    campaign = make_campaign()
    campaign["completed_experiments"] = 3

    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        campaign=campaign,
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert calls["designer"] == []
    assert calls["persist"] == []
    assert calls["queue"] == []

    assert campaign["status"] == "completed"


# ============================================================
# DESIGNER OUTCOMES
# ============================================================

@pytest.mark.parametrize(
    "designer_status",
    [
        "needs_clarification",
        "validation_failed",
    ],
)
def test_unsuccessful_designer_result_pauses_campaign(
    monkeypatch,
    designer_status,
):
    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        designer_status=designer_status,
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert len(calls["designer"]) == 1
    assert calls["persist"] == []
    assert calls["queue"] == []

    assert campaign["status"] == "paused"
    assert campaign["next_action"] == "manual_review"


def test_designer_exception_pauses_campaign_without_persistence(
    monkeypatch,
):
    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        designer_error=RuntimeError("Simulated Designer failure"),
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert len(calls["designer"]) == 1
    assert calls["persist"] == []
    assert calls["queue"] == []

    assert campaign["status"] == "paused"
    assert campaign["next_action"] == "manual_review"
    assert "Simulated Designer failure" in campaign["stop_reason"]


# ============================================================
# INVALID OR INTERRUPTED CAMPAIGNS
# ============================================================

@pytest.mark.parametrize(
    "status",
    [
        "completed",
        "stopped",
        "failed",
    ],
)
def test_terminal_campaign_is_not_processed(
    monkeypatch,
    status,
):
    campaign = make_campaign(status=status)

    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        campaign=campaign,
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert calls["designer"] == []
    assert calls["persist"] == []
    assert calls["queue"] == []


def test_non_analysing_campaign_is_not_processed(monkeypatch):
    campaign = make_campaign(status="awaiting_approval")

    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        campaign=campaign,
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert calls["designer"] == []
    assert calls["persist"] == []


def test_campaign_without_current_ledger_pauses_safely(monkeypatch):
    campaign = make_campaign()
    campaign["current_ledger_id"] = None

    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        campaign=campaign,
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert calls["designer"] == []
    assert calls["persist"] == []
    assert campaign["status"] == "paused"


def test_campaign_with_incomplete_previous_experiment_pauses(
    monkeypatch,
):
    ledger = make_ledger()
    ledger["status"] = "running"

    _, campaign, _, calls = install_processing_environment(
        monkeypatch,
        ledger=ledger,
    )

    router._process_campaign_after_completion(
        "session-1",
        "campaign-1",
    )

    assert calls["designer"] == []
    assert calls["persist"] == []
    assert campaign["status"] == "paused"


# ============================================================
# AUTO-QUEUE ATOMICITY
# ============================================================

class FakeThread:
    calls = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def start(self):
        self.calls.append(self.kwargs)


def install_queue_environment(
    monkeypatch,
    *,
    ledger_approval="pending",
    run_status="awaiting_approval",
    campaign_status="proposing_next",
):
    db = FakeDB()

    db.tables["research_ledger"] = [{
        "id": "ledger-2",
        "approval_status": ledger_approval,
    }]

    db.tables["agent_runs"] = [{
        "id": "run-2",
        "status": run_status,
    }]

    campaign = make_campaign("auto", campaign_status)

    updates = []

    monkeypatch.setattr(
        router,
        "get_campaign",
        lambda db_arg, campaign_id: campaign,
    )

    def fake_update_campaign(
        db_arg,
        campaign_id,
        expected_status=None,
        values=None,
    ):
        if (
            expected_status is not None
            and campaign["status"] != expected_status
        ):
            raise RuntimeError("Campaign status changed.")

        campaign.update(values or {})
        updates.append(deepcopy(values or {}))
        return campaign

    monkeypatch.setattr(
        router,
        "update_campaign",
        fake_update_campaign,
    )

    FakeThread.calls = []

    monkeypatch.setattr(
        router.threading,
        "Thread",
        FakeThread,
    )

    return db, campaign, updates


def test_auto_queue_claims_ledger_and_run_before_starting_worker(
    monkeypatch,
):
    db, campaign, updates = install_queue_environment(monkeypatch)

    queued = router._queue_auto_followup(
        db,
        campaign,
        {
            "ledger_id": "ledger-2",
            "agent_run_id": "run-2",
        },
    )

    assert queued is True

    assert db.tables["research_ledger"][0]["approval_status"] == "approved"
    assert db.tables["agent_runs"][0]["status"] == "pending"

    assert campaign["status"] == "running"
    assert campaign["next_action"] == "executing_followup"

    assert len(FakeThread.calls) == 1

    call = FakeThread.calls[0]

    assert call["args"] == (
        "session-1",
        "ledger-2",
        "run-2",
    )

    assert call["daemon"] is True


def test_auto_queue_does_not_reapprove_already_processed_ledger(
    monkeypatch,
):
    db, campaign, _ = install_queue_environment(
        monkeypatch,
        ledger_approval="approved",
    )

    queued = router._queue_auto_followup(
        db,
        campaign,
        {
            "ledger_id": "ledger-2",
            "agent_run_id": "run-2",
        },
    )

    assert queued is False
    assert FakeThread.calls == []
    assert db.tables["agent_runs"][0]["status"] == "awaiting_approval"


def test_auto_queue_rolls_back_ledger_if_run_claim_fails(
    monkeypatch,
):
    db, campaign, updates = install_queue_environment(
        monkeypatch,
        run_status="completed",
    )

    with pytest.raises(
        RuntimeError,
        match="Could not queue",
    ):
        router._queue_auto_followup(
            db,
            campaign,
            {
                "ledger_id": "ledger-2",
                "agent_run_id": "run-2",
            },
        )

    assert db.tables["research_ledger"][0]["approval_status"] == "pending"

    assert db.tables["agent_runs"][0]["status"] == "completed"

    assert updates == []
    assert FakeThread.calls == []


def test_auto_queue_refuses_campaign_that_is_no_longer_proposing(
    monkeypatch,
):
    db, campaign, updates = install_queue_environment(
        monkeypatch,
        campaign_status="stopped",
    )

    queued = router._queue_auto_followup(
        db,
        campaign,
        {
            "ledger_id": "ledger-2",
            "agent_run_id": "run-2",
        },
    )

    assert queued is False
    assert updates == []
    assert FakeThread.calls == []


# ============================================================
# FOLLOW-UP DESIGNER EVIDENCE BOUNDARY
# ============================================================

def make_research_request():
    return {
        "development_start": "2024-01-01",
        "development_end": "2024-03-31",
        "validation_start": "2024-04-01",
        "validation_end": "2024-06-30",
        "holdout_start": "2024-07-01",
        "holdout_end": "2024-09-30",
        "universe": {
            "type": "symbols",
            "symbols": ["TEST"],
        },
        "features": [
            {
                "type": "rsi",
                "parameters": {
                    "period": 9,
                },
            },
        ],
        "entry_conditions": [],
        "evaluation_horizons": [1, 5],
    }


def make_followup_ledger():
    evidence = make_evidence()

    evidence["research_config"].update({
        "development_start": "2024-01-01",
        "development_end": "2024-03-31",
        "validation_start": "2024-04-01",
        "validation_end": "2024-06-30",
        "holdout_start": "2024-07-01",
        "holdout_end": "2024-09-30",
    })

    return {
        "id": "ledger-1",
        "status": "completed",
        "approval_status": "approved",
        "proposal": {
            "research_request": make_research_request(),
        },
        "evidence_summary": evidence,
        "decision": {
            "experiment_id": "EXP-TEST-001",
        },
    }


def make_designer_response():
    return {
        "status": "proposal_validated",
        "research_question": "Does the original relationship persist?",
        "hypothesis": "The original relationship remains consistent.",
        "rationale": "One controlled follow-up.",
        "expected_learning": "Assess the isolated change.",
        "experiment_type": "feature_filter",
        "confidence": "medium",
        "validated_request": {},
        "validation_errors": [],
        "assistant_message": "The proposal passed validation.",
        "usage": {
            "total_tokens": 50,
        },
        "provider": "test",
        "model": "test-model",
    }


def test_followup_designer_receives_only_development_and_validation(
    monkeypatch,
):
    previous_ledger = make_followup_ledger()
    captured = {}

    def fake_graph(**kwargs):
        captured.update(kwargs)
        return make_designer_response()

    monkeypatch.setattr(
        followup,
        "run_follow_up_research_design",
        fake_graph,
    )

    result = followup.build_followup_design(
        session_id="session-1",
        campaign=make_campaign(),
        previous_ledger=previous_ledger,
        recommendation=make_recommendation(),
    )

    supplied_evidence = captured["evidence_summary"]

    assert set(supplied_evidence["stages"]) == {
        "development",
        "validation",
    }

    assert "final_holdout" not in supplied_evidence["stages"]

    assert "holdout_start" not in supplied_evidence["research_config"]
    assert "holdout_end" not in supplied_evidence["research_config"]

    assert captured["previous_experiment_id"] == "EXP-TEST-001"
    assert captured["previous_ledger_id"] == "ledger-1"

    assert (
        "Add only the specified confirmation condition."
        in captured["user_message"]
    )

    assert result["status"] == "proposal_validated"


def test_followup_designer_rejects_holdout_recommendation_reference(
    monkeypatch,
):
    called = []

    monkeypatch.setattr(
        followup,
        "run_follow_up_research_design",
        lambda **kwargs: called.append(kwargs),
    )

    recommendation = make_recommendation()

    recommendation["evidence_refs"] = [
        "stages.development.summary.signal_count",
        "stages.final_holdout.summary.signal_count",
    ]

    with pytest.raises(
        followup.CampaignFollowUpError,
        match="development and validation",
    ):
        followup.build_followup_design(
            session_id="session-1",
            campaign=make_campaign(),
            previous_ledger=make_followup_ledger(),
            recommendation=recommendation,
        )

    assert called == []


@pytest.mark.parametrize(
    "ledger_status,approval_status",
    [
        ("running", "approved"),
        ("completed", "pending"),
        ("proposed", "pending"),
        ("failed", "approved"),
    ],
)
def test_followup_requires_completed_approved_previous_experiment(
    monkeypatch,
    ledger_status,
    approval_status,
):
    previous_ledger = make_followup_ledger()

    previous_ledger["status"] = ledger_status
    previous_ledger["approval_status"] = approval_status

    called = []

    monkeypatch.setattr(
        followup,
        "run_follow_up_research_design",
        lambda **kwargs: called.append(kwargs),
    )

    with pytest.raises(followup.CampaignFollowUpError):
        followup.build_followup_design(
            session_id="session-1",
            campaign=make_campaign(),
            previous_ledger=previous_ledger,
            recommendation=make_recommendation(),
        )

    assert called == []
