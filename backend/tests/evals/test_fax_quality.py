from evals.run_fax_quality import score


def test_holdout_excludes_all_pilot_links(tmp_path):
    import json
    from evals.run_extraction import cohort_samples

    keys = ("packet_id", "synthea_patient_id", "encounter_id", "source_note_id")
    pilot = dict.fromkeys(keys, "pilot")
    independent = dict.fromkeys(keys, "independent") | {"specialty": "radiology"}
    rows = [independent | {key: "pilot"} for key in keys] + [independent]
    for folder, items in (("pilot", [pilot]), ("packets", rows)):
        root = tmp_path / "fax_packets" / folder
        root.mkdir(parents=True)
        (root / "manifest.jsonl").write_text("\n".join(map(json.dumps, items)))
    encounters = tmp_path / "member_history" / "csv"
    encounters.mkdir(parents=True)
    (encounters / "encounters.csv").write_text("Id,START\nindependent,2026-01-01\n")
    samples = cohort_samples(tmp_path, holdout=True)
    assert [packet for packet, _, _ in samples] == ["independent"]


def test_urgency_reading_is_distinct_from_deadline_and_review():
    samples = [(key, {"urgency": "expedited"}) for key in (b"low", b"gap", b"high", b"wrong", b"absent")]

    def extract(data, *, force_ocr):
        assert force_ocr
        if data == b"absent":
            return {}
        return {"urgency": {
            "value": "standard" if data == b"wrong" else "expedited",
            "confidence": {b"low": 0.819, b"gap": 0.82, b"high": 0.85, b"wrong": 1}[data],
        }}

    report = score(samples, extract)
    assert report["urgency"] == {
        "expedited": 5, "read_standard": 1, "unread": 1, "remained_standard": 4,
    }
    fields = report["fields"]["urgency"]
    assert fields["low"] == fields["flagged"] == 2
    assert fields["correct"] == 3 and fields["gap_pp"] == -30


def test_missing_diagnosis_requires_successful_extraction_and_no_invention():
    def extract(data, *, force_ocr):
        if data == b"bad":
            raise ValueError("unreadable")
        if data == b"invented":
            return {"diagnosis_codes": {"value": ["M54.50"], "confidence": 1}}
        return {}

    report = score([(key, {"diagnosis_codes": None}) for key in (b"ok", b"bad", b"invented")], extract)
    assert report["errors"] == {"ValueError": 1}
    assert report["fields"]["diagnosis_codes"]["correct"] == 1
    assert report["fields"]["diagnosis_codes"]["total"] == 3
