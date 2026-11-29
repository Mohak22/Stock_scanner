# -*- coding: utf-8 -*-
"""
Created on Sun Nov 29 10:52:52 2026

@author: mohak
"""

from api.research_assistant import router


class FakeResponse:
    def __init__(self, data=None):
        self.data = data or []


class FakeQuery:
    def __init__(self, db, table):
        self.db = db
        self.table = table
        self.operation = "select"
        self.payload = None
        self.filters = {}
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

    def limit(self, value):
        self.limit_value = value
        return self

    def execute(self):
        rows = self.db.tables.setdefault(self.table, [])

        matched = [
            row for row in rows
            if all(row.get(key) == value
                   for key, value in self.filters.items())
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
                {key: row[key] for key in columns if key in row}
                for row in matched
            ]

        return FakeResponse(matched)


class FakeDB:
    def __init__(self, ledgers, runs):
        self.tables = {
            "research_ledger": ledgers,
            "agent_runs": runs,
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


def test_recovery_queues_approved_run_left_awaiting_approval(monkeypatch):
    FakeThread.calls = []

    db = FakeDB(
        [make_ledger()],
        [make_run("awaiting_approval")],
    )

    monkeypatch.setattr(router, "_db", lambda: db)
    monkeypatch.setattr(router.threading, "Thread", FakeThread)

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
    FakeThread.calls = []

    db = FakeDB(
        [make_ledger()],
        [make_run("running")],
    )

    monkeypatch.setattr(router, "_db", lambda: db)
    monkeypatch.setattr(router.threading, "Thread", FakeThread)

    recovered = router.resume_interrupted_runs()

    assert recovered == 1
    assert db.tables["agent_runs"][0]["status"] == "pending"
    assert (
        db.tables["agent_runs"][0]["current_step"]
        == "recovered_after_restart"
    )


def test_recovery_starts_already_pending_approved_run(monkeypatch):
    FakeThread.calls = []

    db = FakeDB(
        [make_ledger()],
        [make_run("pending")],
    )

    monkeypatch.setattr(router, "_db", lambda: db)
    monkeypatch.setattr(router.threading, "Thread", FakeThread)

    recovered = router.resume_interrupted_runs()

    assert recovered == 1
    assert db.tables["agent_runs"][0]["status"] == "pending"
    assert len(FakeThread.calls) == 1


def test_recovery_does_not_restart_completed_run(monkeypatch):
    FakeThread.calls = []

    db = FakeDB(
        [make_ledger()],
        [make_run("completed")],
    )

    monkeypatch.setattr(router, "_db", lambda: db)
    monkeypatch.setattr(router.threading, "Thread", FakeThread)

    recovered = router.resume_interrupted_runs()

    assert recovered == 0
    assert db.tables["agent_runs"][0]["status"] == "completed"
    assert FakeThread.calls == []


def test_recovery_does_not_execute_rejected_proposal(monkeypatch):
    FakeThread.calls = []

    ledger = make_ledger()
    ledger["approval_status"] = "rejected"

    db = FakeDB(
        [ledger],
        [make_run("cancelled")],
    )

    monkeypatch.setattr(router, "_db", lambda: db)
    monkeypatch.setattr(router.threading, "Thread", FakeThread)

    recovered = router.resume_interrupted_runs()

    assert recovered == 0
    assert FakeThread.calls == []