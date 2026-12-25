# -*- coding: utf-8 -*-
"""
Created on Thu Dec 24 12:14:52 2026

@author: mohak
"""



# -*- coding: utf-8 -*-
"""Cancellation behaviour for approved AI research execution."""

from types import SimpleNamespace

import pytest

from api.research_assistant import router


class FakeResponse:
    def __init__(self, data=None):
        self.data = data if data is not None else []


class FakeQuery:
    def __init__(self, db, table):
        self.db = db
        self.table = table
        self.payload = None
        self.filters = {}

    def update(self, payload):
        self.payload = payload
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def select(self, columns="*"):
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.table, [])

        matched = [
            row for row in rows
            if all(
                row.get(key) == value
                for key, value in self.filters.items()
            )
        ]

        if self.payload is not None:
            for row in matched:
                row.update(self.payload)

        return FakeResponse(matched)


class FakeDB:
    def __init__(self):
        self.tables = {
            "agent_runs": [
                {"id": "run-1", "status": "pending"}
            ],
            "research_ledger": [
                {"id": "ledger-1", "status": "approved"}
            ],
        }

    def table(self, name):
        return FakeQuery(self, name)


def test_cancellation_persists_run_and_ledger(monkeypatch):
    db = FakeDB()
    job_updates = []

    monkeypatch.setattr(
        router.job_store,
        "update",
        lambda *args, **kwargs: job_updates.append(
            (args, kwargs)
        ),
    )

    router._mark_research_cancelled(
        db,
        "run-1",
        "ledger-1",
        "Campaign stopped by user.",
    )

    run = db.tables["agent_runs"][0]
    ledger = db.tables["research_ledger"][0]

    assert run["status"] == "cancelled"
    assert run["current_step"] == "cancelled_by_user"
    assert run["error_message"] == "Campaign stopped by user."

    assert ledger["status"] == "cancelled"
    assert ledger["decision"]["execution_status"] == "cancelled"

    assert len(job_updates) == 1
    assert job_updates[0][0] == ("run-1",)
    assert job_updates[0][1]["status"] == router.JobStatus.CANCELLED


def test_cancellation_does_not_mark_run_or_ledger_failed(monkeypatch):
    db = FakeDB()

    monkeypatch.setattr(
        router.job_store,
        "update",
        lambda *args, **kwargs: None,
    )

    router._mark_research_cancelled(
        db,
        "run-1",
        "ledger-1",
        "User cancellation.",
    )

    assert db.tables["agent_runs"][0]["status"] != "failed"
    assert db.tables["research_ledger"][0]["status"] != "failed"


def test_execution_worker_handles_research_cancelled_without_failure(
    monkeypatch,
):
    db = FakeDB()
    job_updates = []

    ledger = {
        "id": "ledger-1",
        "session_id": "session-1",
        "agent_run_id": "run-1",
        "approval_status": "approved",
        "campaign_id": None,
        "proposal": {
            "research_request": {},
        },
    }

    monkeypatch.setattr(router, "_db", lambda: db)

    monkeypatch.setattr(
        router,
        "_get_ledger_entry",
        lambda *args: ledger,
    )

    monkeypatch.setattr(
        router,
        "ResearchRequest",
        SimpleNamespace(
            model_validate=lambda value: object()
        ),
    )

    monkeypatch.setattr(
        router,
        "ResearchDataRepository",
        lambda: object(),
    )

    def cancel_execution(*args, **kwargs):
        raise router.ResearchCancelled(
            "Campaign stopped by user."
        )

    monkeypatch.setattr(
        router,
        "execute_research",
        cancel_execution,
    )

    monkeypatch.setattr(
        router,
        "save_experiment",
        lambda *args, **kwargs: pytest.fail(
            "A cancelled execution must not save an experiment."
        ),
    )

    monkeypatch.setattr(
        router.job_store,
        "create",
        lambda **kwargs: None,
    )

    monkeypatch.setattr(
        router.job_store,
        "update",
        lambda *args, **kwargs: job_updates.append(
            (args, kwargs)
        ),
    )

    router._execute_approved_research(
        "session-1",
        "ledger-1",
        "run-1",
    )

    run = db.tables["agent_runs"][0]
    updated_ledger = db.tables["research_ledger"][0]

    assert run["status"] == "cancelled"
    assert run["current_step"] == "cancelled_by_user"

    assert updated_ledger["status"] == "cancelled"
    assert (
        updated_ledger["decision"]["execution_status"]
        == "cancelled"
    )

    assert run["status"] != "failed"
    assert updated_ledger["status"] != "failed"

    assert job_updates[-1][1]["status"] == router.JobStatus.CANCELLED

