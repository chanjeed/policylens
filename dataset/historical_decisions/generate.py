"""Generate and verify the synthetic historical PA decision CSV."""

import argparse
import csv
import json
import random
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parent
DATASET = ROOT.parent
SOURCE = DATASET / "member_history" / "csv"
POLICIES = DATASET / "synthetic_policies"
AS_OF = datetime(2027, 4, 1, tzinfo=timezone.utc)
MAX_TURNAROUND = 9 * 24 * 60
DEADLINE_MINUTES = {"expedited": 72 * 60, "standard": 7 * 24 * 60}
FIELDS = (
    "case_id", "member_id", "provider_npi", "encounter_id", "plan_id",
    "service_code", "policy_id", "policy_version", "urgency", "received_at",
    "due_at", "decided_at", "turnaround_minutes", "final_decision",
    "decided_by_role", "requested_units", "approved_units", "reason", "criterion_ids",
    "criteria_results", "ai_recommendation", "denial_reason", "case_evidence",
)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def load_sources():
    sys.path.insert(0, str(DATASET / "pa_requests"))
    try:
        from build import synthetic_npi
    finally:
        sys.path.pop(0)

    member_ids = {
        row["Id"] for row in read_csv(SOURCE / "patients.csv")
        if not row["DEATHDATE"] or date.fromisoformat(row["DEATHDATE"]) >= AS_OF.date()
    }
    provider_ids = sorted({row["Id"] for row in read_csv(SOURCE / "providers.csv")})
    npis = {provider_id: synthetic_npi(index) for index, provider_id in enumerate(provider_ids, 1)}
    encounters = {
        row["Id"]: (row["PATIENT"], npis[row["PROVIDER"]])
        for row in read_csv(SOURCE / "encounters.csv")
        if row["PATIENT"] in member_ids and row["PROVIDER"] in npis
    }
    manifest = json.loads((POLICIES / "policy_manifest.json").read_text(encoding="utf-8"))
    policy_source = json.loads((POLICIES / "policies.json").read_text(encoding="utf-8"))
    examples_by_policy = {f"SYN-{item['number']:03d}": item for item in policy_source}
    policies = {
        (policy["policy_id"], policy["version"]): {
            **policy, "example": examples_by_policy[policy["policy_id"]]
        }
        for policy in manifest
    }
    if not encounters or not policies:
        raise ValueError("No eligible synthetic encounters or policies")
    return encounters, policies


def build_case_assessment(case_id, policy, decision, requested_units, approved_units):
    example = policy["example"]
    evidence = {
        "request_note": f"Requested service: {example['title']}.",
        "clinical_findings": example["negative"] if decision == "denied" else example["positive"],
        "supporting_documentation": f"Included supporting document: {example['document']}.",
    }
    if decision == "partial":
        evidence["supporting_documentation"] = (
            f"The {example['document']} addresses {approved_units} of {requested_units} "
            "requested visits. The packet gives no supporting details for the remaining visits."
        )
    findings = (
        "met",
        "not_met" if decision == "denied" else "met",
        "unclear" if decision == "partial" else "met",
    )
    criteria_results = [
        {
            "criterion_id": criterion["criterion_id"],
            "result": result,
            "citation": {
                "case_id": case_id,
                "source": "case_evidence",
                "section": section,
                "excerpt": excerpt,
            },
        }
        for criterion, result, (section, excerpt) in zip(policy["criteria"], findings, evidence.items())
    ]
    recommendation = "approve" if all(result == "met" for result in findings) else "pend_for_review"
    return criteria_results, recommendation, evidence


def generate_rows(count, seed, encounters, policies):
    rng = random.Random(seed)
    encounter_ids = sorted(encounters)
    first_visit_by_member = {}
    for encounter_id in encounter_ids:
        member_id, _ = encounters[encounter_id]
        first_visit_by_member.setdefault(member_id, encounter_id)
    first_visits = list(first_visit_by_member.values())
    rng.shuffle(first_visits)
    policy_options = [policies[key] for key in sorted(policies)]
    start_date = max(date.fromisoformat(policy["effective_date"]) for policy in policy_options)
    start = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    last_receipt = AS_OF - timedelta(minutes=MAX_TURNAROUND + 1)
    receipt_window = int((last_receipt - start).total_seconds() // 60)
    if receipt_window < 0:
        raise ValueError("No receipt dates fit between policy activation and the simulation cutoff")

    for number in range(1, count + 1):
        encounter_id = (
            first_visits[number - 1] if number <= len(first_visits) else rng.choice(encounter_ids)
        )
        member_id, provider_npi = encounters[encounter_id]
        policy = rng.choice(policy_options)
        urgency = "expedited" if rng.random() < 0.13 else "standard"
        deadline = DEADLINE_MINUTES[urgency]
        if rng.random() < 0.035:
            turnaround = rng.randint(deadline + 1, min(deadline + 2 * 24 * 60, MAX_TURNAROUND))
        else:
            turnaround = int(rng.triangular(30, deadline, deadline * 0.28))
        received = start + timedelta(minutes=rng.randrange(receipt_window + 1))
        decided = received + timedelta(minutes=turnaround)

        is_therapy = policy["service_type"] == "therapy"
        requested_units = rng.randint(4, 12) if is_therapy else 1
        criteria = [item["criterion_id"] for item in policy["criteria"]]
        outcome = rng.random()
        if outcome < 0.18:
            decision, role, approved_units = "denied", "physician", 0
            criterion_ids = criteria[1:2]
            reason = f"Coverage criterion {criteria[1]} was not met. {policy['example']['negative']}"
        elif is_therapy and outcome < 0.35:
            decision, role = "partial", "physician"
            approved_units = rng.randint(1, requested_units - 1)
            criterion_ids = criteria[2:3]
            reason = (
                f"Approved {approved_units} of {requested_units} requested visits. "
                f"The submitted documentation under {criteria[2]} supports only those visits."
            )
        else:
            decision = "approved"
            role = "physician" if policy["service_type"] == "surgery" or rng.random() < 0.25 else "nurse"
            approved_units = requested_units
            criterion_ids = criteria
            reason = "The reviewer confirmed all required coverage and documentation criteria."

        case_id = f"PA-HIST-{number:06d}"
        results, recommendation, evidence = build_case_assessment(
            case_id, policy, decision, requested_units, approved_units
        )
        yield {
            "case_id": case_id, "member_id": member_id,
            "provider_npi": provider_npi, "encounter_id": encounter_id,
            "plan_id": policy["plan_id"], "service_code": policy["service_codes"][0],
            "policy_id": policy["policy_id"], "policy_version": policy["version"],
            "urgency": urgency, "received_at": received.isoformat(),
            "due_at": (received + timedelta(minutes=deadline)).isoformat(),
            "decided_at": decided.isoformat(), "turnaround_minutes": str(turnaround),
            "final_decision": decision, "decided_by_role": role,
            "requested_units": str(requested_units), "approved_units": str(approved_units),
            "reason": reason, "criterion_ids": "|".join(criterion_ids),
            "criteria_results": json.dumps(results, separators=(",", ":")),
            "ai_recommendation": recommendation,
            "denial_reason": reason if decision == "denied" else "",
            "case_evidence": json.dumps(evidence, separators=(",", ":")),
        }


def verify_rows(rows, count, encounters, policies):
    seen = set()
    outcomes = Counter()
    late = 0
    for row in rows:
        case_id = row["case_id"]

        def require(condition, description):
            if not condition:
                raise ValueError(f"{case_id}: {description}")

        require(case_id.startswith("PA-HIST-") and case_id not in seen, "invalid or duplicate case ID")
        seen.add(case_id)
        require(encounters.get(row["encounter_id"]) == (row["member_id"], row["provider_npi"]), "broken encounter reference")
        policy = policies.get((row["policy_id"], row["policy_version"]))
        require(policy is not None, "unknown policy version")
        require(row["plan_id"] == policy["plan_id"] and row["service_code"] in policy["service_codes"], "wrong plan or service")
        received, due, decided = (datetime.fromisoformat(row[key]) for key in ("received_at", "due_at", "decided_at"))
        require(all(value.utcoffset() == timedelta(0) for value in (received, due, decided)), "timestamps must be UTC")
        require(received.date() >= date.fromisoformat(policy["effective_date"]), "policy not yet effective")
        require(received < decided < AS_OF, "invalid decision time")
        require(due - received == timedelta(minutes=DEADLINE_MINUTES[row["urgency"]]), "wrong decision deadline")
        require(decided - received == timedelta(minutes=int(row["turnaround_minutes"])), "wrong turnaround")
        late += decided > due

        decision = row["final_decision"]
        role = row["decided_by_role"]
        requested, approved = int(row["requested_units"]), int(row["approved_units"])
        cited = row["criterion_ids"].split("|")
        criteria = [item["criterion_id"] for item in policy["criteria"]]
        require(decision in {"approved", "denied", "partial"}, "unknown result")
        require(role in {"nurse", "physician"} and (decision == "approved" or role == "physician"), "invalid reviewer role")
        require(row["reason"].strip() and all(item in criteria for item in cited), "missing reason or unknown criterion")
        require(requested > 0 and (policy["service_type"] == "therapy" or requested == 1), "invalid requested units")
        if decision == "approved":
            require(approved == requested and cited == criteria, "approval must cover the full request")
        elif decision == "denied":
            require(approved == 0 and cited == criteria[1:2] and policy["example"]["negative"] in row["reason"], "denial needs a specific unmet criterion")
        else:
            require(0 < approved < requested and cited == criteria[2:3] and cited[0] in row["reason"], "partial approval needs supported units and a specific criterion")
        results = json.loads(row["criteria_results"])
        evidence = json.loads(row["case_evidence"])
        require([item["criterion_id"] for item in results] == criteria, "incomplete criterion results")
        findings = [item["result"] for item in results]
        expected_findings = {
            "approved": ["met", "met", "met"],
            "denied": ["met", "not_met", "met"],
            "partial": ["met", "met", "unclear"],
        }
        require(findings == expected_findings[decision], "wrong criterion results")
        sections = ("request_note", "clinical_findings", "supporting_documentation")
        for item, section in zip(results, sections):
            citation = item["citation"]
            require(
                citation["case_id"] == case_id
                and citation["source"] == "case_evidence"
                and citation["section"] == section
                and citation["excerpt"]
                and citation["excerpt"] == evidence.get(section),
                f"unresolved citation for {item['criterion_id']}",
            )
        recommendation = "approve" if all(result == "met" for result in findings) else "pend_for_review"
        require(row["ai_recommendation"] == recommendation, "wrong AI recommendation")
        require(
            row["denial_reason"] == (row["reason"] if decision == "denied" else ""),
            "wrong denial reason",
        )
        outcomes[decision] += 1
    if len(seen) != count:
        raise ValueError(f"Expected {count:,} decisions, found {len(seen):,}")
    return outcomes, late


def write_csv(path, count, seed, encounters, policies):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=path.parent, delete=False
    )
    temporary_path = Path(handle.name)
    try:
        with handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(generate_rows(count, seed, encounters, policies))
        summary = verify_rows(read_csv(temporary_path), count, encounters, policies)
        temporary_path.replace(path)
        return summary
    finally:
        temporary_path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=20_000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=ROOT / "historical_decisions.csv")
    parser.add_argument("--verify", action="store_true", help="Validate an existing CSV")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be positive")
    encounters, policies = load_sources()
    if args.verify:
        outcomes, late = verify_rows(read_csv(args.output), args.count, encounters, policies)
    else:
        outcomes, late = write_csv(args.output, args.count, args.seed, encounters, policies)
    print(
        f"Verified {sum(outcomes.values()):,} decisions: {dict(sorted(outcomes.items()))}. "
        f"Decisions after deadline: {late:,}."
    )


if __name__ == "__main__":
    main()
