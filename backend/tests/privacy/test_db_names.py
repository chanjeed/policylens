"""Only synthetic names in isolated in-memory records."""

from datetime import date

from app.database.models import Case, Patient, now
from app.privacy.db_names import load_names, mask_names


def test_load_names_reads_only_patient_directory_without_flushing(sessions):
    with sessions() as db:
        db.add(Case(provider_id="demo", deadline_at=now(), extracted={
            "patient_name": {"value": "Other Person"}, "provider": {"name": "Other Clinic"},
        }))
        db.flush()
        patient = Patient(id="p", first_name="花子", last_name="田中",
                          birth_date=date(1980, 1, 1), gender="F")
        db.add(patient)
        assert load_names(db) == ()
        assert patient in db.new
        db.flush()
        names = load_names(db)
        assert mask_names("田中花子の案件", names) == "[redacted]の案件"
        assert mask_names("Other Person at Other Clinic", names) == "Other Person at Other Clinic"


def test_mask_names_preserves_boundaries_and_masks_overlapping_names():
    names = ("Casey", "Casey Example", "Example Test", "Li", "A.B", "Straße")
    question = "List ＣＡＳＥＹ\tExa\u200bmple Test, li, A.B, AxB and STRASSE"
    assert mask_names(question, names) == (
        "List [redacted], [redacted], [redacted], AxB and [redacted]"
    )


def test_mask_names_handles_japanese_spacing_and_particles():
    question = "患者試験太郎さんと試験　太郎の状況とCaseyの状況"
    assert mask_names(question, ("試験 太郎", "casey")) == (
        "患者[redacted]さんと[redacted]の状況と[redacted]の状況"
    )
    assert mask_names(question, ()) == question
    assert mask_names(question, ("Other",)) == question
