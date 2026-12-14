"""PDF page extraction and real Tesseract OCR for image-only pages."""

import csv
import io
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.services.documents.validation import MAX_DOCUMENT_BYTES
from app.libs.ai.model_client import AnalysisUnavailable

MAX_PAGES = 200
MAX_PAGE_CHARACTERS = 26_000
PDF_LOGGER = logging.getLogger("pypdf")
# The parser may include source fragments in warnings. The public worker error is generic.
PDF_LOGGER.addHandler(logging.NullHandler())
PDF_LOGGER.propagate = False


@dataclass(frozen=True)
class SourcePage:
    number: int
    text: str
    confidence: float
    source: str


class UnreadableDocument(ValueError):
    """The document cannot be examined safely by this worker."""


def _run(args: list[str], *, timeout: int, data: bytes | None = None) -> bytes:
    try:
        process = subprocess.run(
            args,
            capture_output=True,
            stdin=subprocess.DEVNULL if data is None else None,
            input=data,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise AnalysisUnavailable("OCR could not complete in the allotted time.") from None
    if process.returncode:
        raise UnreadableDocument("OCR could not read the PDF page.")
    return process.stdout


def render_fax_page(data: bytes, page: int) -> tuple[bytes, int]:
    """Rasterize one bounded page without sending PDF objects or metadata to the browser."""
    if not 1 <= page <= MAX_PAGES or len(data) > MAX_DOCUMENT_BYTES:
        raise UnreadableDocument("Invalid preview request.")
    info = _run(["pdfinfo", "-"], data=data, timeout=6)
    match = re.search(rb"^Pages:\s+(\d{1,6})\s*$", info, re.MULTILINE)
    count = int(match[1]) if match else 0
    if not page <= count <= MAX_PAGES or re.search(rb"^Encrypted:\s+yes", info, re.MULTILINE):
        raise UnreadableDocument("Invalid page or unsupported PDF.")
    image = _run(
        ["pdftoppm", "-q", "-f", str(page), "-l", str(page), "-scale-to", "2000",
         "-singlefile", "-png", "-"],
        data=data, timeout=18,
    )
    if not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise UnreadableDocument("No preview available.")
    return image, count


def _tesseract(data: bytes, pages: list[int]) -> list[SourcePage]:
    result = []
    with TemporaryDirectory(prefix="policylens-ocr-") as directory:
        root = Path(directory)
        pdf = root / "source.pdf"
        pdf.write_bytes(data)
        for page in pages:
            image = root / "raster"
            _run(
                ["pdftoppm", "-q", "-f", str(page), "-l", str(page), "-r", "220",
                 "-gray", "-png", "-singlefile", str(pdf), str(image)],
                timeout=18,
            )
            image = image.with_suffix(".png")
            raw = _run(["tesseract", str(image), "stdout", "-l", "eng", "--psm", "6", "tsv"], timeout=20)
            lines = {}
            strengths = []
            for row in csv.DictReader(io.StringIO(raw.decode("utf-8", "replace")), delimiter="\t"):
                token = (row.get("text") or "").strip()
                if row.get("level") != "5" or not token:
                    continue
                key = tuple(row.get(name) for name in ("block_num", "par_num", "line_num"))
                lines.setdefault(key, []).append(token)
                try:
                    confidence = float(row["conf"])
                except (ValueError, TypeError):
                    confidence = 0.0
                strengths.append(max(0.0, min(100.0, confidence)))
            text = "\n".join(" ".join(words) for words in lines.values())
            confidence = round(sum(strengths) / (100 * len(strengths)), 3) if strengths else 0.0
            result.append(SourcePage(page, text[:MAX_PAGE_CHARACTERS], confidence, "ocr"))
            image.unlink(missing_ok=True)
    return result


def read_pdf(data: bytes, *, force_ocr: bool = False) -> list[SourcePage]:
    if not data.startswith(b"%PDF-") or len(data) > MAX_DOCUMENT_BYTES:
        raise UnreadableDocument("The file is not a supported PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > MAX_PAGES:
            raise UnreadableDocument("The PDF is encrypted or exceeds the page limit.")
        count = len(reader.pages)
        if count == 0:
            raise UnreadableDocument("The PDF has no pages.")
        pages = [
            SourcePage(index, (page.extract_text() or "").strip()[:MAX_PAGE_CHARACTERS], 1.0, "embedded")
            for index, page in enumerate(reader.pages, 1)
        ] if not force_ocr else []
    except (PdfReadError, OSError, ValueError, EOFError, TypeError, KeyError, IndexError):
        raise UnreadableDocument("The PDF could not be read.") from None
    images = list(range(1, count + 1)) if force_ocr else [
        page.number for page in pages if not re.search(r"[A-Za-z0-9]{3}", page.text)
    ]
    text_pages = {page.number: page for page in pages}
    if images:
        text_pages.update({page.number: page for page in _tesseract(data, images)})
    return [text_pages[number] for number in range(1, count + 1)]
