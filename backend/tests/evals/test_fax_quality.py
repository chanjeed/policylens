from evals.run_fax_quality import score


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
    assert fields["low"] == fields["flagged"] == 1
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
