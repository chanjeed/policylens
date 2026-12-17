"""Answer questions about an authorized case using read-only tools and verified sources."""

import re

from app.agents.copilot import agent
from app.agents.copilot.progress import report
from app.agents.copilot.tools import patient_answer, run_read_tool, tool_answer
from app.privacy import known_identifiers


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
        if name in {"review_criteria", "search_evidence"}:
            report("evidence")
            answer, refs = retrieve(db, case, model, question, previous_question,
                                    checklist=name == "review_criteria")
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
    intent = "case_evidence" if {"review_criteria", "search_evidence"}.intersection(calls) else calls[0]
    return intent, "\n\n".join(answers), citations


def retrieve(db, case, model, question, previous_question=None, *, checklist=False):
    """Rank authorized documents, then render the model's selections from those sources."""
    analysis = agent.active_analysis(db, case)
    if not analysis:
        return "An analysis for the current document version is unavailable. A reviewer must verify the evidence.", []
    if checklist:
        return agent.criteria_answer(case, analysis.result, agent.document_ids(db, case))
    documents, groups = agent.case_sources(db, case, analysis.result)
    # Release the read transaction while embedding and generating the answer.
    db.commit()
    query = f"{question}\n{previous_question}" if previous_question else question
    sources = agent.rank_sources(case, model, query, groups)
    if not sources:
        return agent.criteria_answer(case, analysis.result, documents)

    selection = agent.select_sources(model, question, previous_question, sources)
    lines, citations = agent.verified_excerpts(selection, sources)
    # An already satisfied alternative can explain why a short duration isn't a gap.
    include_paths = re.search(r"\b(?:exceptions?|alternative pathways?)\b|例外|代替経路", question, re.I)
    if selection.criteria != "none" or include_paths:
        summary, refs = agent.criteria_answer(
            case, analysis.result, documents, pending_only=selection.criteria == "pending" and not include_paths,
        )
        lines.insert(0, summary)
        citations.extend(ref for ref in refs if ref not in citations)
    if not lines:
        return "No verified source was found for this question in the current analysis.", []
    return "\n".join(lines), citations
