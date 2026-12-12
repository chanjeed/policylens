"""Verify that the fax, PA, and historical fixtures all join to one Synthea cohort."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


DATASET = Path(__file__).resolve().parent


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def json_rows(path):
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(generated):
    source = DATASET / "member_history" / "csv"
    patients = {row["Id"] for row in csv_rows(source / "patients.csv")}
    providers = {row["Id"] for row in csv_rows(source / "providers.csv")}
    encounters = {row["Id"]: row for row in csv_rows(source / "encounters.csv")}
    require(len(patients) == 2_000, "Expected 2,000 members in the shared cohort")

    def encounter_for(member, encounter_id):
        encounter = encounters.get(encounter_id)
        require(
            member in patients and encounter is not None and encounter["PATIENT"] == member
            and encounter["PROVIDER"] in providers,
            f"Broken member or provider relationship for encounter {encounter_id}",
        )
        return encounter

    note_ids = {
        row[""] for row in csv_rows(DATASET / "mtsamples.csv")
        if row["transcription"].strip()
    }

    def fax_manifest(name, count):
        directory = generated / "fax_packets" / name
        rows = list(json_rows(directory / "manifest.jsonl"))
        packets = {row["packet_id"]: row for row in rows}
        require(len(packets) == len(rows) == count, f"Wrong fax count in {name}")
        for packet, row in packets.items():
            encounter_for(row["synthea_patient_id"], row["encounter_id"])
            require(row["source_note_id"] in note_ids, f"Missing source note for {packet}")
            require((directory / f"{packet}.pdf").is_file(), f"Missing PDF for {packet}")
        return packets

    faxes = fax_manifest("packets", 300)
    fax_manifest("pilot", 10)
    intake = generated / "pa_requests" / "generated"
    fax_directory = (generated / "fax_packets" / "packets").resolve()
    requests = list(json_rows(intake / "manifest.jsonl"))
    require(Counter(row["channel"] for row in requests) == {"portal": 2_500, "fhir": 2_500},
            "Wrong PA submission counts")
    request_members = set()
    provider_npis = {}
    linked_faxes = set()
    for row in requests:
        member = row["member_id"]
        encounter = encounter_for(member, row["encounter_id"])
        require(row["source_provider_id"] == encounter["PROVIDER"], "Wrong PA source provider")
        npi = provider_npis.setdefault(encounter["PROVIDER"], row["provider_npi"])
        require(npi == row["provider_npi"], "Inconsistent PA provider identifier")
        request_members.add(member)
        packet = row["fax_packet_id"]
        if packet:
            fax = faxes.get(packet)
            require(fax and (member, row["encounter_id"]) == (fax["synthea_patient_id"], fax["encounter_id"]),
                    "PA case and linked fax have different source identities")
            require([(intake / path).resolve() for path in row["attachments"]] == [fax_directory / f"{packet}.pdf"],
                    "PA attachment does not point to its linked fax")
            linked_faxes.add(packet)
        for path in row["attachments"]:
            attachment = (intake / path).resolve()
            require(generated in attachment.parents and attachment.is_file(), "PA attachment is missing or out of tree")

    history = list(csv_rows(generated / "historical_decisions" / "historical_decisions.csv"))
    require(len(history) == len({row["case_id"] for row in history}) == 20_000, "Wrong historical decision count")
    historical_members = set()
    for row in history:
        encounter = encounter_for(row["member_id"], row["encounter_id"])
        npi = provider_npis.setdefault(encounter["PROVIDER"], row["provider_npi"])
        require(npi == row["provider_npi"], "PA and historical provider identifiers disagree")
        historical_members.add(row["member_id"])
    require(request_members == historical_members == patients, "PA and historical data must cover the shared cohort")
    case_count = len({row["case_id"] for row in requests})
    require(case_count == 4_750 and linked_faxes, "Expected 4,750 PA cases and linked fax attachments")
    print(f"FAX: {len(faxes)} packets, {len({row['synthea_patient_id'] for row in faxes.values()})} members")
    print(f"PA: {len(requests)} submissions, {case_count} cases, {len(request_members)} members, {len(linked_faxes)} linked faxes")
    print(f"History: {len(history)} decisions, {len(historical_members)} members")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generated-root", type=Path, default=DATASET)
    args = parser.parse_args()
    verify(args.generated_root.resolve())
