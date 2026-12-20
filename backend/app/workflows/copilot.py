"""Answer questions about an authorized case using read-only tools and verified sources."""

from app.agents.copilot import agent
from app.agents.copilot.progress import report
from app.agents.copilot.tools import patient_answer, run_read_tool, tool_answer
from app.privacy import known_identifiers
from app.services.analysis.passages import build_passages


def run(db, case, principal, question, previous, due_answer, metrics, *, previous_question=None):
    """Protect the conversation, let the model choose tools and run reads locally."""
    identifiers = known_identifiers(
        case.id, case.case_number, case.external_id, case.member_id, case.provider_id, case.extracted,
        include_names=False,
    )
    model = agent.copilot_model(metrics, db)
    question, previous_question = agent.protect_questions(
        model, identifiers, case.received_at, question, previous_question,
    )

    report("selecting")
    calls = agent.choose_tools(model, case, principal, question, previous_question or previous)
    metrics["tools"] = calls
    return _run_read_tools(db, case, principal, model, calls, question, previous_question, due_answer)


def _run_read_tools(db, case, principal, model, calls, question, previous_question, due_answer):
    answers, citations = [], []
    for name in calls:
        if name in agent.PATIENT_TOOLS:
            continue
        if name in {"review_criteria", "search_evidence", "policy_text"}:
            report("evidence")
            answer, refs = retrieve(db, case, model, question, previous_question,
                                    checklist=name == "review_criteria", policy_only=name == "policy_text")
            citations.extend(ref for ref in refs if ref not in citations)
        elif name == "expedited_risk":
            report("records")
            answer = due_answer(db)
        else:
            report("records")
            answer = tool_answer(name, run_read_tool(db, case, name, principal))
        answers.append(answer)
    # Apply combined history filters once, after all inference. Patient records stay local.
    patient_calls = agent.PATIENT_TOOLS.keys() & calls
    if patient_calls:
        report("history")
        answers.append(patient_answer(db, case, principal, patient_calls))
    intent = "case_evidence" if {"review_criteria", "search_evidence", "policy_text"}.intersection(calls) else calls[0]
    return intent, "\n\n".join(answers), citations


def retrieve(db, case, model, question, previous_question=None, *, checklist=False, policy_only=False):
    """Rank authorized documents, then render the model's selections from those sources."""
    analysis = agent.active_analysis(db, case)
    if not analysis:
        return "An analysis for the current document version is unavailable. A reviewer must verify the evidence.", []
    if checklist:
        return agent.criteria_answer(case, analysis.result, agent.document_ids(db, case))
    result = analysis.result
    query = f"{question}\n{previous_question}" if previous_question else question
    if policy_only:
        # Patient quotes and the checklist cannot establish the wording of a policy.
        rules = agent._policy(db, result)
        db.commit()
        if rules:
            sources = agent.rank_sources(case, model, query, {"policy": rules})
            if sources:
                selection = agent.select_sources(model, question, previous_question, sources)
                lines, _ = agent.verified_excerpts(selection, sources)
                if lines:
                    return "\n".join(lines), []
        return "No verified passage was found in the policy edition used for this review.", []
    documents = agent.document_ids(db, case)
    # Preserve the worker's passage numbering before filtering by document.
    passages = [p for p in build_passages(result.get("pages", [])) if p.document_id in documents]
    db.commit()
    sources = agent.saved_sources(case, result, documents, passages, query)
    if sources:
        selection = agent.select_sources(model, question, previous_question, sources)
        lines, citations = agent.verified_excerpts(selection, sources)
        if selection.criteria != "none" and (result.get("criteria") or result.get("criteria_results")):
            return agent.criteria_answer(
                case, result, documents, pending_only=selection.criteria == "pending",
            )
        if lines:
            return "\n".join(lines), citations

    groups = {"clinical": passages, "policy": agent._policy(db, result)}
    db.commit()
    sources = agent.rank_sources(case, model, query, groups)
    if not sources:
        return agent.criteria_answer(case, result, documents)

    selection = agent.select_sources(model, question, previous_question, sources)
    lines, citations = agent.verified_excerpts(selection, sources)
    if selection.criteria != "none":
        summary, refs = agent.criteria_answer(
            case, result, documents, pending_only=selection.criteria == "pending",
        )
        lines.insert(0, summary)
        citations.extend(ref for ref in refs if ref not in citations)
    if not lines:
        return "No verified source was found for this question in the current analysis.", []
    return "\n".join(lines), citations
