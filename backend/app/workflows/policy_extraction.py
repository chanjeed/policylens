"""Choose how to draft a policy and run one upload through human-review staging."""

from collections.abc import Callable

from app.libs.ai.model_client import AnalysisUnavailable, InferenceTimeout, OllamaClient
from app.libs.ocr import UnreadableDocument
from app.observability.telemetry import Operation, span
from app.services.policies import extraction, extraction_job as jobs, lcd_candidates
from app.workflows._compat import worker_entrypoint


def process_policy_once(session_factory) -> bool:
    """Claim one upload, then release its database lock before OCR and inference."""
    upload = jobs.claim_upload(session_factory)
    if upload is None:
        return False
    with span("policy.extract", policy_version_id=upload.record_id, revision=upload.revision) as operation:
        process_upload(
            session_factory, upload, operation,
            extract_policy=worker_entrypoint(extract_policy, _DEFAULT_EXTRACTOR, extraction),
            fallback=extraction.fallback_draft,
        )
    return True


def process_upload(
    session_factory, upload: jobs.Upload, extraction: Operation, *,
    extract_policy: Callable[..., dict], fallback: Callable[[str | None, list[str]], dict],
) -> None:
    """Preserve readable pages for an editor even if the model cannot suggest criteria."""
    progress = jobs.ExtractionProgress(session_factory, upload)
    pages = []
    error = None
    try:
        pages = jobs.read_pages(upload.data)
        progress.report("analyzing")
        client = jobs.extraction_client(session_factory, upload, progress)
        suggestions = extract_policy(pages, source=upload.source, on_batch=progress.start_batch, model=client)
    except InferenceTimeout:
        error = "suggestions_timeout"
    except UnreadableDocument:
        pages = []
        error = "unreadable_pdf"
    except AnalysisUnavailable:
        error = "suggestions_unavailable" if pages else "ocr_unavailable"

    if error:
        extraction.fail(error)
        suggestions = fallback(upload.source, pages)
    jobs.save_draft(session_factory, upload, pages, suggestions, error)


def extract_policy(
    pages: list[str], *, model: OllamaClient | None = None, source: str | None = None,
    on_batch: Callable[[int, int, int], None] | None = None,
) -> dict:
    """Choose a source-based strategy, then verify the resulting draft for human review."""
    with span("policy.select") as selection:
        lcd = lcd_candidates.metadata(pages)
        fields = lcd or lcd_candidates.labelled_fields(pages)
        cover = lcd_candidates.cover_fields(pages[0]) if source == "synthetic" and pages and not lcd else {}
        labelled = extraction.labelled_criteria(pages) if source == "synthetic" and not lcd else []
        classify = (source in {"public", "cms"} or bool(lcd) or len(pages) > 20
                    or (bool(source or fields.get("policy_id")) and sum(map(len, pages)) > 14_000))
        if classify:
            excerpts = lcd_candidates.candidates(pages, lcd=bool(lcd))
            codes = lcd_candidates.service_codes(excerpts) or cover.get("service_codes", [])
            if labelled:
                excerpts = [lcd_candidates.Passage(rule.page, rule.text) for rule in labelled]
            groups = lcd_candidates.batches(excerpts)
            selection.set(page_count=len(pages), input_count=len(excerpts),
                          char_count=sum(len(item.text) for item in excerpts), batch_count=len(groups))
            if not excerpts:
                raise AnalysisUnavailable("No eligible excerpts. Review the source manually.")
        else:
            selected = extraction.input_pages(pages)
            selection.set(page_count=len(selected), char_count=sum(map(len, selected.values())))
            if not selected:
                raise AnalysisUnavailable("No text was available for policy extraction.")
    if classify:
        return extraction.classify_excerpts(
            pages, fields, excerpts, groups, codes,
            labelled=bool(labelled), model=model, on_batch=on_batch,
        )
    return extraction.draft_from_pages(pages, selected, labelled, cover, source=source, model=model)


_DEFAULT_EXTRACTOR = extract_policy
