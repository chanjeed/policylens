"""Register all mapped classes for the API, worker and Alembic."""

from app.database.models.auth import APIAuthState, User
from app.database.models.cases import Case, Document, InformationRequest, Submission
from app.database.models.common import new_id, now
from app.database.models.patients import HistoricalDecision, Patient
from app.database.models.policies import PolicyChunk, PolicyVersion, Vector
from app.database.models.quality import FeedbackCandidate, QualityRun
from app.database.models.review import Analysis, Audit, Decision, Job, ReviewerNote

__all__ = [
    "APIAuthState", "User", "Analysis", "Audit", "Case", "Decision", "Document", "FeedbackCandidate",
    "HistoricalDecision", "InformationRequest", "Job", "Patient", "PolicyChunk", "PolicyVersion",
    "QualityRun", "ReviewerNote", "Submission", "Vector", "new_id", "now",
]
