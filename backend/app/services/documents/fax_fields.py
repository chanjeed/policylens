"""Return only a verified value from a standalone, labelled fax line."""

import csv
import io
import re
from dataclasses import dataclass

from PIL import Image

from app.libs.ocr import UnreadableDocument, _run, render_fax_page

_FIELDS = {
    "service_code": (
        r"(?:service code|requested service|requested procedure)",
        r"(?:SYN-SVC-[0-9]{3}|[0-9]{5}|[A-Z][0-9]{4}|[0-9]{4}[FT])",
    ),
    "diagnosis_codes": (r"(?:diagnosis(?: codes?)?|icd-?10(?:-cm)?)", r"[A-TV-Z][0-9][A-Z0-9](?:\.[A-Z0-9]{1,4})?"),
    "urgency": (r"(?:urgency|priority)", r"(?:standard|expedited)"),
}
_UNAVAILABLE = "No safe field preview available."


@dataclass(frozen=True)
class _Word:
    text: str
    confidence: float
    left: int
    top: int
    right: int
    bottom: int


def _read_lines(raw: bytes, width: int, height: int) -> list[list[_Word]]:
    lines = {}
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8")), delimiter="\t", quoting=csv.QUOTE_NONE)
    for row in rows:
        if row["level"] != "5":
            continue
        left, top = int(row["left"]), int(row["top"])
        right, bottom = left + int(row["width"]), top + int(row["height"])
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise UnreadableDocument(_UNAVAILABLE)
        key = (row["block_num"], row["par_num"], row["line_num"])
        lines.setdefault(key, []).append(_Word(row["text"], float(row["conf"]), left, top, right, bottom))
    return list(lines.values())


def _locate(lines: list[list[_Word]], label: str, expected: str, width: int, height: int) -> _Word:
    prefix = re.compile(label + r" ?:", re.IGNORECASE | re.ASCII)
    matches = [line for line in lines if prefix.match(" ".join(word.text for word in line))]
    if len(matches) != 1:
        raise UnreadableDocument(_UNAVAILABLE)
    line = matches[0]
    value = line[-1]
    if (
        not value.text.isascii() or value.text.casefold() != expected.casefold()
        or not prefix.fullmatch(" ".join(word.text for word in line[:-1]))
        or any(not 82 <= word.confidence <= 100 for word in line)
    ):
        raise UnreadableDocument(_UNAVAILABLE)

    # Bound the crop independently of OCR confidence and require an adjacent, aligned label.
    w, h = value.right - value.left, value.bottom - value.top
    if not (8 <= h <= min(96, height // 12) and h <= w <= min(512, width // 2, len(expected) * h * 1.5)):
        raise UnreadableDocument(_UNAVAILABLE)
    for previous, current in zip(line, line[1:]):
        if not (0 < current.left - previous.right <= h and previous.top < value.bottom
                and previous.bottom > value.top):
            raise UnreadableDocument(_UNAVAILABLE)
    # A second OCR block can be on the same physical row, even inside the value box.
    for other in lines:
        if other is not line and any(word.top < value.bottom and word.bottom > value.top for word in other):
            raise UnreadableDocument(_UNAVAILABLE)
    return value


def render_fax_field(data: bytes, page: int, field: str, expected: str) -> bytes:
    """Locate an exact value locally and re-encode just its pixels without page metadata."""
    if field not in _FIELDS or not isinstance(expected, str):
        raise UnreadableDocument(_UNAVAILABLE)
    label, pattern = _FIELDS[field]
    if not re.fullmatch(pattern, expected, re.IGNORECASE | re.ASCII):
        raise UnreadableDocument(_UNAVAILABLE)
    try:
        png, _ = render_fax_page(data, page)
        raw = _run(["env", "OMP_THREAD_LIMIT=1", "tesseract", "stdin", "stdout", "-l", "eng",
                    "--psm", "6", "tsv"], data=png, timeout=20)
        with Image.open(io.BytesIO(png), formats=["PNG"]) as image:
            lines = _read_lines(raw, *image.size)
            value = _locate(lines, label, expected, *image.size)
            crop = image.crop((value.left, value.top, value.right, value.bottom)).convert("L")
            crop.info.clear()
            output = io.BytesIO()
            crop.save(output, format="PNG")
            return output.getvalue()
    except (OSError, ValueError, TypeError, KeyError, csv.Error, Image.DecompressionBombError):
        raise UnreadableDocument(_UNAVAILABLE) from None
