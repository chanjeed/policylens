"""Reject unsupported duration claims even if the model returned met."""

import pytest

from app.services.analysis.durations import duration_supported

CARE = "At least six completed weeks of conservative care for the current episode."
KNEE = "At least eight completed weeks of nonsurgical management for the affected knee."


@pytest.mark.parametrize("quote,expected", [
    ("Conservative care this episode: 42 days completed. No motor deficit.", True),
    ("Conservative care this episode: 41 days completed. No motor deficit.", False),
    ("The patient completed 43 days of conservative care.", True),
    ("Conservative care continued for six weeks.", True),
    ("Conservative care continued for 5 to 6 weeks.", False),
    ("Conservative care continued for about six weeks.", False),
    ("The patient completed under 42 days of conservative care.", False),
    ("Conservative care will be completed in 42 days.", False),
    ("Conservative care planned for 42 days.", False),
    ("Conservative care was not completed for 42 days.", False),
    ("The prior episode included six completed weeks of conservative care.", False),
    ("Another patient completed six weeks of conservative care.", False),
    ("Conservative care started. Pain lasted for 42 days.", False),
    ("Conservative care started while another treatment lasted 42 days.", False),
    ("Pain lasted 42 days and conservative care started today.", False),
    ("The patient hasn't completed 42 days of conservative care.", False),
    ("History of completed conservative care for 42 days.", False),
    ("Care for this episode lasted for 42 days.", False),
    ("Conservative care lasted two months.", False),
    ("Conservative care continued for six weeks. A second note states 41 days.", False),
])
def test_conservative_care(quote, expected):
    assert duration_supported(CARE, quote) is expected


@pytest.mark.parametrize("quote,expected", [
    ("Nonsurgical care for the affected knee lasted exactly 56 completed days.", True),
    ("Nonsurgical care for the affected knee lasted only 55 completed days.", False),
    ("The affected knee was managed nonsurgically for eight completed weeks.", True),
    ("Affected right knee: nine weeks of nonsurgical treatment completed. Left knee: one week.", True),
    ("Affected right knee: one week of nonsurgical treatment completed. Left knee: nine weeks.", False),
    ("Right knee: one week. Affected left knee: 56 completed days of nonsurgical care.", True),
    ("Left knee: 56 completed days of nonsurgical care. Right knee: one week.", False),
    ("Affected left knee: 56 completed days of nonsurgical care. Left knee: one week.", False),
    ("Affected right knee and left knee: 56 completed days of nonsurgical care.", False),
    ("Affected right knee: 56 completed days of surgical care. Left knee: nonsurgical treatment.", False),
    ("Affected right knee: one week. Another note: 56 completed days of nonsurgical care.", False),
    ("The affected knee is painful. Nonsurgical shoulder care lasted 56 days.", False),
    ("Nonsurgical treatment for the unaffected knee lasted 56 days.", False),
])
def test_duration_belongs_to_the_affected_knee(quote, expected):
    assert duration_supported(KNEE, quote) is expected


def test_duration_comparison_does_not_drop_other_constraints():
    assert duration_supported("42 days of care.", "Six weeks of care.") is True
    assert duration_supported("42 days of care.", "Seven weeks of care.") is False
    assert duration_supported("Six weeks and two visits.", "Six weeks of care.") is False
    assert duration_supported("Two visits.", "Two visits.") is None
    assert duration_supported("Two months.", "Eight weeks.") is None
