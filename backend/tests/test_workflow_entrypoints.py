"""Keep the business logic in one place while supporting existing imports."""

from importlib import import_module

import pytest


@pytest.mark.parametrize("workflow, legacy, commands", [
    ("case_intake", "services.cases.intake", ("intake_json", "intake_fax", "correct_intake")),
    ("case_analysis", "services.analysis.pipeline", ("analyze_case",)),
    ("case_decision", "services.cases.decisions", ("decide",)),
    ("policy_extraction", "services.policies.extraction", ("process_policy_once", "extract_policy")),
    ("copilot", "agents.copilot.agent", ("run", "retrieve")),
])
def test_legacy_paths_expose_the_workflow_implementation(workflow, legacy, commands):
    module = import_module(f"app.workflows.{workflow}")
    previous = import_module(f"app.{legacy}")
    for name in commands:
        command = getattr(module, name)
        assert command.__module__ == module.__name__
        assert getattr(previous, name) is command
        if legacy.startswith("services.cases."):
            assert getattr(import_module("app.services.cases"), name) is command


@pytest.mark.parametrize("module", ["app.services.analysis.pipeline", "app.workflows.case_analysis"])
def test_analysis_worker_uses_replaced_entrypoint(sessions, monkeypatch, module):
    from app.workers.processor import process_once
    from app.workflows.case_intake import intake_json

    with sessions.begin() as db:
        case = intake_json(db, provider_id="plan-a", actor_id="intake", payload={
            "case_id": "workflow-case", "submission_id": "workflow-submission",
        })
    calls = []

    def analyze(**kwargs):
        calls.append(kwargs)
        return {"recommendation": "manual_review", "missing_fields": []}

    monkeypatch.setattr(module + ".analyze_case", analyze)
    assert process_once(sessions)
    assert len(calls) == 1
    assert calls[0]["case"]["id"] == case.id
    assert {"audit", "policies", "read_policy_pages", "read_policy_index"} <= calls[0].keys()
