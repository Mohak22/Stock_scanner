# -*- coding: utf-8 -*-
"""
Created on Sun Nov 29 10:52:52 2026

@author: mohak
"""


# -*- coding: utf-8 -*-
"""Recovery tests for approved research runs and campaign workflows."""

from api.research_assistant import router


class FakeResponse:
    def __init__(self, data=None):
        self.data = data if data is not None else []


class FakeQuery:
    def __init__(self, db, table):
        self.db = db
        self.table = table
        self.operation = "select"
        self.payload = None
        self.filters = {}
        self.in_filters = {}
        self.selected_columns = None
        self.limit_value = None

    def select(self, columns="*", **kwargs):
        self.selected_columns = columns
        return self

    def update(self, payload):
        self.operation = "update"
        self.payload = payload
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def in_(self, key, values):
        self.in_filters[key] = set(values)
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.table, [])

        matched = [
            row for row in rows
            if all(
                row.get(key) == value
                for key, value in self.filters.items()
            )
            and all(
                row.get(key) in values
                for key, values in self.in_filters.items()
            )
        ]

        if self.limit_value is not None:
            matched = matched[:self.limit_value]

        if self.operation == "update":
            for row in matched:
                row.update(self.payload)

        if self.selected_columns and self.selected_columns != "*":
            columns = [
                item.strip()
                for item in self.selected_columns.split(",")
            ]
            matched = [
                {
                    key: row[key]
                    for key in columns
                    if key in row
                }
                for row in matched
            ]

        return FakeResponse(matched)


class FakeDB:
    def __init__(
        self,
        ledgers=None,
        runs=None,
        campaigns=None,
    ):
        self.tables = {
            "research_ledger": ledgers or [],
            "agent_runs": runs or [],
            "research_campaigns": campaigns or [],
        }

    def table(self, name):
        return FakeQuery(self, name)


class FakeThread:
    calls = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def start(self):
        self.calls.append(self.kwargs)


def make_ledger(run_id="run-1"):
    return {
        "id": "ledger-1",
        "session_id": "session-1",
        "agent_run_id": run_id,
        "approval_status": "approved",
        "status": "proposed",
    }


def make_run(status):
    return {
        "id": "run-1",
        "session_id": "session-1",
        "status": status,
    }


def make_campaign(
    status="analysing",
    mode="semi_auto",
    next_action="designing_followup",
):
    return {
        "id": "campaign-1",
        "session_id": "session-1",
        "status": status,
        "mode": mode,
        "next_action": next_action,
        "completed_experiments": 1,
        "max_experiments": 3,
        "current_ledger_id": "ledger-1",
    }


def install_recovery_environment(monkeypatch, db):
    monkeypatch.setattr(router, "_db", lambda: db)
    monkeypatch.setattr(
        router,
        "_get_ledger_entry",
        lambda db_arg, session_id, ledger_id: next(
            (
                row for row in db.tables["research_ledger"]
                if row["id"] == str(ledger_id)
                and row["session_id"] == str(session_id)
            ),
            {},
        ),
    )
    monkeypatch.setattr(
        router.threading,
        "Thread",
        FakeThread,
    )
    FakeThread.calls = []


# ------------------------------------------------------------
# Existing approved-run recovery scenarios
# ------------------------------------------------------------

def test_recovery_queues_approved_run_left_awaiting_approval(monkeypatch):
    db = FakeDB(
        [make_ledger()],
        [make_run("awaiting_approval")],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router.resume_interrupted_runs()

    assert recovered == 1
    assert db.tables["agent_runs"][0]["status"] == "pending"
    assert len(FakeThread.calls) == 1
    assert FakeThread.calls[0]["args"] == (
        "session-1",
        "ledger-1",
        "run-1",
    )


def test_recovery_requeues_interrupted_running_run(monkeypatch):
    db = FakeDB(
        [make_ledger()],
        [make_run("running")],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router.resume_interrupted_runs()

    assert recovered == 1
    assert db.tables["agent_runs"][0]["status"] == "pending"
    assert (
        db.tables["agent_runs"][0]["current_step"]
        == "recovered_after_restart"
    )


def test_recovery_starts_already_pending_approved_run(monkeypatch):
    db = FakeDB(
        [make_ledger()],
        [make_run("pending")],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router.resume_interrupted_runs()

    assert recovered == 1
    assert db.tables["agent_runs"][0]["status"] == "pending"
    assert len(FakeThread.calls) == 1


def test_recovery_does_not_restart_completed_run(monkeypatch):
    db = FakeDB(
        [make_ledger()],
        [make_run("completed")],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router.resume_interrupted_runs()

    assert recovered == 0
    assert db.tables["agent_runs"][0]["status"] == "completed"
    assert FakeThread.calls == []


def test_recovery_does_not_execute_rejected_proposal(monkeypatch):
    ledger = make_ledger()
    ledger["approval_status"] = "rejected"

    db = FakeDB(
        [ledger],
        [make_run("cancelled")],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router.resume_interrupted_runs()

    assert recovered == 0
    assert FakeThread.calls == []


# ------------------------------------------------------------
# Campaign recovery scenarios
# ------------------------------------------------------------

def test_running_campaign_with_completed_experiment_is_reconciled(
    monkeypatch,
):
    campaign = make_campaign(
        status="running",
        mode="semi_auto",
    )
    ledger = make_ledger()
    ledger["status"] = "completed"

    db = FakeDB(
        [ledger],
        [make_run("completed")],
        [campaign],
    )

    install_recovery_environment(monkeypatch, db)

    completion_calls = []

    def fake_complete(db_arg, campaign_arg, ledger_id):
        completion_calls.append((campaign_arg, ledger_id))
        return {
            **campaign_arg,
            "status": "analysing",
        }

    monkeypatch.setattr(
        router,
        "_complete_campaign",
        fake_complete,
    )

    recovered = router._resume_campaign_progression()

    assert recovered == 1
    assert len(completion_calls) == 1
    assert completion_calls[0][1] == "ledger-1"

    assert len(FakeThread.calls) == 1
    assert FakeThread.calls[0]["args"] == (
        "session-1",
        "campaign-1",
    )


def test_analysing_campaign_resumes_followup_processing(monkeypatch):
    campaign = make_campaign(status="analysing")
    ledger = make_ledger()
    ledger["status"] = "completed"

    db = FakeDB(
        [ledger],
        [make_run("completed")],
        [campaign],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router._resume_campaign_progression()

    assert recovered == 1
    assert len(FakeThread.calls) == 1
    assert FakeThread.calls[0]["args"] == (
        "session-1",
        "campaign-1",
    )
    assert FakeThread.calls[0]["name"] == (
        "campaign-resume-campaign-1"
    )


def test_auto_campaign_with_unpersisted_followup_pauses_for_review(
    monkeypatch,
):
    campaign = make_campaign(
        status="proposing_next",
        mode="auto",
        next_action="persisting_followup",
    )
    campaign["completed_experiments"] = 1

    ledger = make_ledger()
    ledger["trial_number"] = 1
    ledger["status"] = "completed"

    db = FakeDB(
        [ledger],
        [make_run("completed")],
        [campaign],
    )

    install_recovery_environment(monkeypatch, db)

    updates = []

    def fake_update_campaign(
        db_arg,
        campaign_id,
        *,
        values,
        expected_status=None,
    ):
        updates.append({
            "campaign_id": campaign_id,
            "values": values,
            "expected_status": expected_status,
        })
        return {
            **campaign,
            **values,
        }

    monkeypatch.setattr(
        router,
        "update_campaign",
        fake_update_campaign,
    )

    recovered = router._resume_campaign_progression()

    assert recovered == 1
    assert len(updates) == 1
    assert updates[0]["expected_status"] == "proposing_next"
    assert updates[0]["values"]["status"] == "paused"
    assert updates[0]["values"]["next_action"] == "manual_review"
    assert "Manual review is required" in (
        updates[0]["values"]["stop_reason"]
    )
    assert FakeThread.calls == []


def test_auto_campaign_recovers_persisted_pending_followup(monkeypatch):
    campaign = make_campaign(
        status="proposing_next",
        mode="auto",
        next_action="executing_followup",
    )
    campaign["completed_experiments"] = 1

    ledger = make_ledger()
    ledger["trial_number"] = 2
    ledger["approval_status"] = "pending"
    ledger["status"] = "proposed"

    run = make_run("awaiting_approval")

    db = FakeDB(
        [ledger],
        [run],
        [campaign],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router._resume_campaign_progression()

    assert recovered == 1
    assert len(FakeThread.calls) == 1

    call = FakeThread.calls[0]
    assert call["args"] == (
        "campaign-1",
        {
            "ledger_id": "ledger-1",
            "agent_run_id": "run-1",
        },
    )
    assert call["name"] == (
        "campaign-auto-recovery-campaign-1"
    )


def test_auto_campaign_with_partially_approved_followup_is_not_requeued(
    monkeypatch,
):
    campaign = make_campaign(
        status="proposing_next",
        mode="auto",
        next_action="executing_followup",
    )
    campaign["completed_experiments"] = 1

    ledger = make_ledger()
    ledger["trial_number"] = 2
    ledger["approval_status"] = "approved"
    ledger["status"] = "approved"

    db = FakeDB(
        [ledger],
        [make_run("pending")],
        [campaign],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router._resume_campaign_progression()

    assert recovered == 0
    assert FakeThread.calls == []
    assert db.tables["agent_runs"][0]["status"] == "pending"


def test_campaign_recovery_skips_missing_current_ledger(monkeypatch):
    campaign = make_campaign(status="analysing")
    campaign["current_ledger_id"] = None

    db = FakeDB(
        campaigns=[campaign],
    )

    install_recovery_environment(monkeypatch, db)

    recovered = router._resume_campaign_progression()

    assert recovered == 0
    assert FakeThread.calls == []


# ------------------------------------------------------------
# Auto follow-up recovery helper
# ------------------------------------------------------------

def test_recover_auto_followup_queues_only_active_proposing_campaign(
    monkeypatch,
):
    campaign = make_campaign(
        status="proposing_next",
        mode="auto",
        next_action="executing_followup",
    )
    db = FakeDB(campaigns=[campaign])

    monkeypatch.setattr(router, "_db", lambda: db)
    monkeypatch.setattr(
        router,
        "get_campaign",
        lambda db_arg, campaign_id: campaign,
    )

    queue_calls = []

    monkeypatch.setattr(
        router,
        "_queue_auto_followup",
        lambda db_arg, campaign_arg, persisted: (
            queue_calls.append((campaign_arg, persisted))
            or True
        ),
    )

    persisted = {
        "ledger_id": "ledger-next",
        "agent_run_id": "run-next",
    }

    router._recover_auto_followup(
        "campaign-1",
        persisted,
    )

    assert len(queue_calls) == 1
    assert queue_calls[0][0] == campaign
    assert queue_calls[0][1] == persisted


def test_recover_auto_followup_does_not_queue_changed_campaign(
    monkeypatch,
):
    campaign = make_campaign(
        status="stopped",
        mode="auto",
    )
    db = FakeDB(campaigns=[campaign])

    monkeypatch.setattr(router, "_db", lambda: db)
    monkeypatch.setattr(
        router,
        "get_campaign",
        lambda db_arg, campaign_id: campaign,
    )

    def unexpected_queue(*args, **kwargs):
        raise AssertionError(
            "A stopped campaign must not queue a follow-up."
        )

    monkeypatch.setattr(
        router,
        "_queue_auto_followup",
        unexpected_queue,
    )

    router._recover_auto_followup(
        "campaign-1",
        {
            "ledger_id": "ledger-next",
            "agent_run_id": "run-next",
        },
    )
