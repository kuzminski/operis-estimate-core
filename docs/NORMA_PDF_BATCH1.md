# PDF evidence batch — 2026-12-21

Private owner-supplied folder, 25 files, 476 pages. Text extraction using Poppler pdftotext -layout; no OCR. Conservative patterns for full printed catalog/position, first description line, unit, source SHA-256, page and line. No prices or RMS quantities added. Some rows skipped even within supported files. 21 files yielded observations, 3 unsupported layouts, 1 without text. 1,678 observations (1,261 PDF_OBSERVED, 417 PDF_MODIFICATION_HINT). 799 distinct PDF code triples, 64 shared with ATH, 735 additional, 1,143 union vs 408 ATH. Raw code triple counts, not catalog validation or edition coverage.

PDFs are historical navigation evidence only. Descriptions may be truncated and nearby modification-marker detection is not exhaustive. Search hints remain separate from selectable ATH candidates; no direct export eligibility. Confirm the full column, edition, unit and technology in Norma. No mapping of unsupported compact code formats. SQLite integrity OK and zero orphan PDF source links.

Run locally with authorized data:
    python tools/norma_reuse/ingest_pdf_hints.py --base PATH_TO_EXISTING.sqlite --input PDF_DIRECTORY --output PATH_TO_NEW.sqlite --license-basis "documented basis" --permitted-use "documented scope"

Point existing norma_template.py --donors to the enriched database. Results include optional pdf_hints, up to three distinct codes per row. No source documents, excerpts or databases in Git. Keep private data outside Git.

Four synthetic tests passed locally for extraction and ranking helpers; full CLI and Django regression not executed.
