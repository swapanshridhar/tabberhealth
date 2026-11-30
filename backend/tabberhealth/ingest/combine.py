"""Files that are one test, made into one report: a PDF of every page, in the order they were given.

Two printouts from two machines at the same visit are read together, so what's on one is seen beside the other.
"""

from __future__ import annotations

import io

from . import storage

NOT_COMBINABLE = "Only PDFs and photos can be read together."


class CannotCombine(ValueError):
    """A file that isn't a PDF or a photo, or one that won't open. The message says which."""


def combinable(data: bytes, filename: str) -> bool:
    mime = storage.sniff_mime(data, filename)
    return mime == "application/pdf" or mime.startswith("image/")


def combine(files: list[tuple[str, bytes]]) -> bytes:
    """One PDF of every page. A PDF's pages are copied as they are; a photo becomes a page of its own."""
    from pypdf import PdfReader, PdfWriter

    out = PdfWriter()
    for name, data in files:
        mime = storage.sniff_mime(data, name)
        try:
            if mime == "application/pdf":
                out.append(PdfReader(io.BytesIO(data)))
            elif mime.startswith("image/"):
                out.append(PdfReader(io.BytesIO(_photo_page(data))))
            else:
                raise CannotCombine(f"{NOT_COMBINABLE} Add {name} on its own.")
        except CannotCombine:
            raise
        except Exception as e:  # noqa: BLE001 - a damaged or locked file: the person is told which one
            raise CannotCombine(f"{name} couldn’t be opened, so it can’t be read with the others.") from e
    buf = io.BytesIO()
    out.write(buf)
    return buf.getvalue()


def joined_name(names: list[str]) -> str:
    return (" + ".join(names) if len(names) <= 3 else f"{names[0]} + {len(names) - 1} more files")[:300]


def _photo_page(data: bytes) -> bytes:
    """A photo as a one-page PDF, upright, at the size the reader renders pages (pdf.render_page)."""
    from PIL import Image, ImageOps
    from pillow_heif import register_heif_opener

    register_heif_opener()  # iPhone photos are HEIC by default
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=144, quality=92)
    return buf.getvalue()
