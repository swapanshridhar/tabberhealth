"""Makes the made-up files the browser tests upload. Every name, lab and value here is invented.

    docker run --rm --user "$(id -u)" -v "$PWD/e2e/fixtures:/fixtures" --entrypoint python \
      tabberhealth:e2e /fixtures/make_fixtures.py

Run it from the repo root after `docker build -t tabberhealth:e2e .`; the image already has reportlab,
Pillow and the demo report layouts. The results are committed, so the tests don't need this.
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from tabberhealth.demo import reports as R

OUT = Path(__file__).resolve().parent
SAM = R.Patient("Sam", "Placeholder", date(1979, 5, 23), "male")
ALEX = R.Patient("Alex", "Example", date(1981, 2, 14), "male")

SCAN = """Sunrise Imaging Centre
Patient: Placeholder, Sam   DOB: 23/05/1979
Date of study: 15 Oct 2026
Referred by: Dr Morgan Demo
X-RAY CHEST PA VIEW

FINDINGS:
The lungs are clear. The heart size is normal.
No pleural effusion.

IMPRESSION:
Normal chest radiograph.

RECOMMENDATION:
Repeat chest X-ray in 6 months.
Electronically signed by Dr Casey Demo, Radiologist
"""


def text_pdf(text: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1)
    y = 780
    for line in text.splitlines():
        c.drawString(40, y, line)
        y -= 16
    c.save()
    return buf.getvalue()


def picture() -> bytes:
    """A grey shape with no words on it, standing in for a picture of a scan."""
    img = Image.new("L", (320, 400), 16)
    d = ImageDraw.Draw(img)
    d.ellipse((60, 60, 150, 320), fill=90)
    d.ellipse((170, 60, 260, 320), fill=90)
    d.ellipse((130, 180, 210, 300), fill=170)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def card(lines: list[str]) -> bytes:
    """A made-up insurance card, photographed flat: dark words on a pale card, large enough for Tesseract."""
    img = Image.new("RGB", (1000, 630), (236, 240, 246))
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=44)
    y = 60
    for line in lines:
        d.text((60, y), line, fill=(20, 24, 32), font=font)
        y += 80
    buf = io.BytesIO()
    img.save(buf, "PNG")
def page_photo(report: bytes) -> bytes:
    """A phone's photo of a printed page, standing in for a paper report: the page a little turned,
    on a dark desk, so photographing it in the app has a page to find and straighten."""
    from tabberhealth.ingest import pdf

    page = Image.open(io.BytesIO(pdf.render_page(report, 0, scale=2.2))).convert("RGB").rotate(4, expand=True, fillcolor=(46, 40, 36))
    desk = Image.new("RGB", (page.width + 360, page.height + 300), (46, 40, 36))
    desk.paste(page, (180, 150))
    desk.thumbnail((1500, 1500))
    buf = io.BytesIO()
    desk.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def main() -> None:
    lab, _ = R.us_report(SAM, date(2026, 3, 9), {"ldl": 158, "hdl": 44, "triglycerides": 140, "tsh": 2.1, "hemoglobin": 14.2, "glucose_fasting": 97})
    (OUT / "sam-lab-report.pdf").write_bytes(lab)
    other, _ = R.us_report(ALEX, date(2026, 2, 2), {"ldl": 120, "hdl": 51, "tsh": 3.1, "hemoglobin": 13.6})
    (OUT / "alex-lab-report.pdf").write_bytes(other)
    (OUT / "sam-chest-xray-report.pdf").write_bytes(text_pdf(SCAN))
    (OUT / "scan-picture.png").write_bytes(picture())
    (OUT / "insurance-card-front.png").write_bytes(card(["EXAMPLE HEALTH PLAN", "Member: SAM PLACEHOLDER", "Member ID: ZX778899", "Group: 4410"]))
    (OUT / "insurance-card-back.png").write_bytes(card(["Customer service 1-800-555-0100", "Pharmacy help 1-800-555-0101", "Not a real card"]))
    (OUT / "sam-lab-report-photo.png").write_bytes(page_photo(lab))


if __name__ == "__main__":
    main()
