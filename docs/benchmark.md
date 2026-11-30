# Extraction benchmark

> The measurements behind the choice of model are in
> [evals/REPORT.md](../evals/REPORT.md): 48 reports, eight models, and scans read
> from the page image. This page is about `tabberhealth bench`, the quick check you
> can run yourself, and its figures are from before scans went to the page image.

How accurately TabberHealth reads lab reports, measured on generated, made-up
reports whose right answers are known. Run it yourself with
`tabberhealth bench` (it adds temporary people and removes them afterwards).

## Method

Twelve reports, three of each layout, with random patients, dates and values:

- **us**: an American lab report, month-first dates, US units.
- **india**: an Indian lab report, day-first dates, "Ref. By", Indian units.
- **two_page**: results continued on a second page.
- **scanned**: a page rendered to an image, rotated slightly and degraded,
  then read by OCR (tesseract) before anything else.

Each report goes through the real pipeline, exactly as an upload would. Then:

- **precision**: values stored that match a printed value, out of all stored;
- **recall**: printed values found with the right test and the right value;
- per field: test name (marker), value, unit and date of each value found;
  the patient name, birth date and collection date of each report.

## Results (TabberHealth 0.1.0, 4 November 2026, before scans went to the page image)

Run inside the TabberHealth Docker image on an Apple M4 Pro Mac, with Ollama on
the same Mac. 169 printed values across the 12 reports.

| Mode | us | india | two_page | scanned | Overall precision | Overall recall | Seconds per report |
|---|---|---|---|---|---|---|---|
| Built-in rules, no AI | 100% | 100% | 100% | 68% precision, 51% recall | 93.7% | 88.2% | under 2 |
| qwen2.5:7b-instruct | 100% | 100% | 100% | 76% precision, 76% recall | 94.1% | 94.1% | 17–22 |

Percentages for the first three layouts are both precision and recall.
Patient name, birth date (where printed) and collection date were right on
every report in both modes.

## What it means

- **Clear PDFs** from a lab's own system read perfectly, with or without an
  AI. The built-in rules know the common tests; the AI also reads ones they
  don't know.
- **Scans and photos** are the hard part. OCR loses or garbles some values,
  and a text-only model can only work with what OCR gives it. A model that
  can see images reads the page itself, with OCR as a check, once "Check this
  model" has shown it can, or if it's set under "Model for scans and photos".
- **Nothing is filed unchecked.** Values that aren't printed on the page, or
  that disagree with the built-in rules, are held in Review; so a lower recall
  means more for you to type in, not wrong numbers in your charts.
- These are made-up reports in four layouts. Real reports vary more; try
  "Check this model" in Settings → AI to see how a model does on your
  hardware.
