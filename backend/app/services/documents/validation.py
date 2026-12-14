"""Bounded PDF intake and document identity."""

import base64
import binascii
from hashlib import sha256
from pathlib import PurePosixPath
import re


MAX_DOCUMENT_BYTES = 40 * 1024 * 1024
MAX_PORTAL_DOCUMENTS = 4


def safe_filename(filename: str) -> str:
    basename = PurePosixPath(filename.replace("\\", "/")).name
    basename = re.sub(r"[^\w. -]", "-", basename, flags=re.ASCII).strip(". ")
    return basename[:175] or "document.pdf"


def document_identity(data: bytes) -> str:
    if not data or len(data) > MAX_DOCUMENT_BYTES or not data.startswith(b"%PDF-"):
        raise ValueError("invalid_or_oversized_pdf")
    return sha256(data).hexdigest()


def portal_document(name: str, encoded: str) -> tuple[str, bytes]:
    if len(encoded) > (MAX_DOCUMENT_BYTES + 2) // 3 * 4:
        raise ValueError("invalid_or_oversized_pdf")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("invalid_pdf_encoding") from exc
    document_identity(data)
    return safe_filename(name), data
