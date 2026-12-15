"""Only synthetic names in isolated in-memory case records."""

from app.database.models import Case, now
from app.privacy.db_names import load_names, mask_names


def test_load_names_reads_only_explicit_name_fields_without_flushing(sessions):
    with sessions() as db:
        db.add(Case(provider_id="demo", deadline_at=now(), extracted={
            "member_id": {"value": "SYN-MEMBER-123"},
            "service": {"name": "Lumbar MRI"},
            "notes": "Synthetic free text",
        }))
        db.flush()
        assert load_names(db) == ()

        case = Case(provider_id="demo", deadline_at=now(), extracted={
            "patient_name": {"value": "  Ｃasey Example ", "source": "portal"},
            "memberName": "Casey Example",
            "provider": {"name": "試験　太郎", "id": "SYN-PROVIDER-123"},
            "first_name": {"value": None},
            "last_name": "  ",
        })
        db.add(case)
        assert load_names(db) == ()
        assert case in db.new
        db.flush()
        assert load_names(db) == ("Casey Example", "試験 太郎")
        case.extracted = {}
        db.flush()
        assert load_names(db) == ()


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
