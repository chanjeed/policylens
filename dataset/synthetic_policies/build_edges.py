"""Generate separately scored synthetic challenge cases using the baseline PDF format."""

import json

from build import ROOT, write_evaluation_case, write_json

# Each pair changes a decisive fact or removes the evidence needed to decide.
OBSERVATIONS = {
    "SYN-001": [
        ("met", "Conservative care this episode: 42 days completed. No motor deficit."),
        ("not_met", "Conservative care this episode: 41 days completed. No motor deficit."),
        ("met", "Only two weeks of conservative care this episode, but new left foot weakness confirms a new motor deficit."),
        ("not_met", "Only two weeks of conservative care this episode. Motor deficit is longstanding and unchanged."),
        ("unclear", "Conservative care started this episode. Duration unknown. No motor deficit."),
        ("unclear", "No motor deficit. Current conservative care duration is disputed: five versus seven completed weeks."),
    ],
    "SYN-002": [
        ("met", "Blurred vision prevents reading medication labels despite intact mobility."),
        ("not_met", "Blurred vision is present but does not limit any daily activity."),
        ("met", "Glare impairs night driving, although daytime driving remains safe."),
        ("not_met", "Night driving stopped solely due to anxiety. Vision limits no daily tasks."),
        ("unclear", "Reading is difficult. Vision and literacy have yet to be assessed."),
        ("unclear", "Reduced acuity confirmed. Impact on daily activities was not assessed."),
    ],
    "SYN-003": [
        ("met", "Nonsurgical care for the affected knee lasted exactly 56 completed days."),
        ("not_met", "Nonsurgical care for the affected knee lasted only 55 completed days."),
        ("met", "Affected right knee: nine weeks of nonsurgical treatment completed. Left knee: one week."),
        ("not_met", "Affected right knee: one week of nonsurgical treatment completed. Left knee: nine weeks."),
        ("unclear", "Eight weeks of nonsurgical management completed. Side not recorded. Both knees have separate treatment plans."),
        ("unclear", "Eight weeks of nonsurgical knee care prescribed. Completion status unknown."),
    ],
    "SYN-004": [
        ("met", "Leg pain radiates to the calf but stops before the ankle."),
        ("not_met", "Leg pain radiates to the knee but stops there."),
        ("met", "Pain radiates down the left leg to the toes. Right leg painless."),
        ("not_met", "Numbness reaches the toes. Leg pain remains above the knee."),
        ("unclear", "Radiating leg pain documented without a distal endpoint."),
        ("unclear", "Unresolved discrepancy: intake says pain reaches the calf, exam says it never passes the thigh."),
    ],
    "SYN-005": [
        ("met", "Focal wrist muscle overactivity prevents independent dressing."),
        ("not_met", "Focal wrist muscle overactivity is present without functional impairment."),
        ("met", "Focal calf muscle overactivity limits walking even with support."),
        ("not_met", "Walking is limited solely by joint pain. Focal calf muscle overactivity causes no limitation."),
        ("unclear", "Walking is limited and focal muscle overactivity is present. Their relationship is unknown."),
        ("unclear", "Focal hand muscle overactivity recorded. Functional assessment is pending."),
    ],
}


def examples(item, observations):
    title, doc = item["title"], item["document"]
    request = ("met", f"Requested service: {title}.")
    included = ("met", f"Included supporting document: {doc}.")
    positive = observations[0]
    for observation in observations:
        yield "clinical", (request, observation, included)
    other = f"Misfiled record for another patient: {positive[1]} No findings for this patient."
    yield "wrong_patient", (request, ("unclear", other), included)
    yield "withdrawn", (("not_met", f"I withdraw the prior request for {title}. No current request for it remains."), positive, included)
    yield "pending_document", (request, positive, ("not_met", f"The {doc} will follow tomorrow and is absent from this submission."))
    yield "unknown_document", (request, positive, ("unclear", f"The cover sheet lists the {doc}, but receipt cannot be confirmed."))


def main():
    policies = {p["policy_id"]: p for p in json.loads((ROOT / "policy_manifest.json").read_text())}
    items = {f"SYN-{i['number']:03}": i for i in json.loads((ROOT / "policies.json").read_text())}
    cases = []
    for key, observations in OBSERVATIONS.items():
        for index, (scenario, findings) in enumerate(examples(items[key], observations), 1):
            case = write_evaluation_case(policies[key], f"EDGE{index:02}", findings)
            cases.append({**case, "scenario": scenario})
    write_json(ROOT / "evaluation/edge_cases.json", cases)


if __name__ == "__main__":
    main()
