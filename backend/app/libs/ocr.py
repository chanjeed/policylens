"""PDF page extraction and real Tesseract OCR for image-only pages."""

import csv
import io
import logging
import re
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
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
    date_candidate: str | None = None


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


def _render_dpi(page) -> int:
    """Limit enlargement on pages with one low-resolution scan."""
    resources = page["/Resources"] if "/Resources" in page else {}
    if not isinstance(resources, dict) or "/XObject" not in resources:
        return 220
    objects = resources["/XObject"]
    if not isinstance(objects, dict) or len(objects) != 1:
        return 220
    scan = objects[next(iter(objects))]
    if not isinstance(scan, dict) or scan.get("/Subtype") != "/Image":
        return 220
    width, height = scan.get("/Width"), scan.get("/Height")
    if (isinstance(width, int) and isinstance(height, int)
            and 0 < width * 72 <= page.mediabox.width * 100
            and 0 < height * 72 <= page.mediabox.height * 100):
        return 150
    if (isinstance(width, int) and isinstance(height, int)
            and 100 * page.mediabox.width < width * 72 < 200 * page.mediabox.width
            and 100 * page.mediabox.height < height * 72 < 200 * page.mediabox.height):
        return 180
    return 220


def _deskew(image: Image.Image) -> Image.Image:
    """Align small scan tilts by maximizing horizontal ink concentration."""
    small = image.copy()
    small.thumbnail((650, 650))
    ink = small.point(lambda x: 255 if x < 175 else 0)

    def concentration(angle):
        rows = ink.rotate(angle, fillcolor=0).resize((1, ink.height), Image.Resampling.BOX)
        return sum(x * x for x in rows.tobytes())

    angle = max([0] + [i / 5 for i in range(-8, 9) if i], key=concentration)
    if not angle:
        return image
    return image.rotate(angle, Image.Resampling.BICUBIC, fillcolor=255)


def _ocr_line(words: list[str]) -> str:
    """Join split UUID tokens only if the complete line is a UUID."""
    compact = "".join(words)
    if re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", compact, re.I):
        return compact
    return " ".join(words)


def _retry_date(image, lines, bounds):
    """Read at most one damaged ISO date line. Keep original OCR text intact."""
    labels = {"service date", "encounter date", "date of service"}
    indexes = [i for i, line in enumerate(lines) if line.rstrip(":").casefold() in labels]
    if len(indexes) != 1 or indexes[0] + 1 >= len(lines):
        return None
    i = indexes[0] + 1
    raw = lines[i]
    if (len(raw) > 18 or sum(c.isdigit() for c in raw) < 4
            or re.fullmatch(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}", raw)):
        return None
    top, bottom = bounds[i]
    if not 0 < bottom - top <= 150 or image.width > 4000:
        return None
    crop = image.crop((0, max(0, top - 12), image.width, min(image.height, bottom + 12)))
    buffer = io.BytesIO()
    crop.resize((int(crop.width * 1.5), int(crop.height * 1.5))).save(buffer, "PNG")
    value = _run(["tesseract", "stdin", "stdout", "--psm", "7", "-c",
                  "tessedit_char_whitelist=0123456789-"], data=buffer.getvalue(), timeout=5).strip()
    if not re.fullmatch(rb"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value.decode("ascii")).isoformat()
    except ValueError:
        return None


def _tesseract(data: bytes, pages: list[int], reader: PdfReader) -> list[SourcePage]:
    result = []
    with TemporaryDirectory(prefix="policylens-ocr-") as directory:
        root = Path(directory)
        pdf = root / "source.pdf"
        pdf.write_bytes(data)
        for page in pages:
            image = root / "raster"
            dpi = _render_dpi(reader.pages[page - 1])
            _run(
                ["pdftoppm", "-q", "-f", str(page), "-l", str(page), "-r", str(dpi),
                 "-gray", "-png", "-singlefile", str(pdf), str(image)],
                timeout=18,
            )
            image = image.with_suffix(".png")
            aligned = None
            if dpi == 180:
                with Image.open(image) as scan:
                    if scan.width * scan.height <= 12_000_000:
                        aligned = _deskew(scan.convert("L"))
                        aligned.save(image, compress_level=1)
            raw = _run(["tesseract", str(image), "stdout", "-l", "eng", "--psm", "6", "tsv"], timeout=20)
            lines = {}
            bounds = {}
            strengths = []
            for row in csv.DictReader(io.StringIO(raw.decode("utf-8", "replace")), delimiter="\t"):
                token = (row.get("text") or "").strip()
                if row.get("level") != "5" or not token:
                    continue
                key = tuple(row.get(name) for name in ("block_num", "par_num", "line_num"))
                lines.setdefault(key, []).append(token)
                if aligned is not None:
                    top = int(row["top"])
                    bottom = top + int(row["height"])
                    start, end = bounds.get(key, (top, bottom))
                    bounds[key] = min(start, top), max(end, bottom)
                try:
                    confidence = float(row["conf"])
                except (ValueError, TypeError):
                    confidence = 0.0
                strengths.append(max(0.0, min(100.0, confidence)))
            content = [_ocr_line(words) for words in lines.values()]
            text = "\n".join(content)
            candidate = None
            if aligned is not None and len(text) <= MAX_PAGE_CHARACTERS:
                candidate = _retry_date(aligned, content, list(bounds.values()))
            confidence = round(sum(strengths) / (100 * len(strengths)), 3) if strengths else 0.0
            result.append(SourcePage(page, text[:MAX_PAGE_CHARACTERS], confidence, "ocr", candidate))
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
        text_pages.update({page.number: page for page in _tesseract(data, images, reader)})
    return [text_pages[number] for number in range(1, count + 1)]
