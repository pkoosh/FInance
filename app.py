from __future__ import annotations

import os
import re
from typing import Dict

from flask import Flask, render_template, request


PROMPT_PREFIX = (
    "You are an expert financial analyst. Analyze this document and extract exactly: "
    "1) COMPANY SNAPSHOT - what they do, size, market position in 3 sentences max "
    "2) KEY FINANCIALS - revenue, growth, margins, debt, cash. Numbers only "
    "3) WHAT IMPROVED - top 3 positives with specific data "
    "4) WHAT DETERIORATED - top 3 red flags with specific data "
    "5) TOP RISKS - 3 most material risks "
    "6) MANAGEMENT TONE - confident, cautious, or evasive and why "
    "7) ANALYST VERDICT - one paragraph, the single most important thing to know about this company right now. "
    "Be concise. Use numbers. No generic statements.\n\n"
    "DOCUMENT TEXT:\n"
)

SECTION_LABELS = [
    "COMPANY SNAPSHOT",
    "KEY FINANCIALS",
    "WHAT IMPROVED",
    "WHAT DETERIORATED",
    "TOP RISKS",
    "MANAGEMENT TONE",
    "ANALYST VERDICT",
]


def extract_pdf_text(file_bytes: bytes) -> str:
    """
    Extract all text from a PDF using PyMuPDF (fitz).
    """
    try:
        import fitz  # type: ignore
    except ModuleNotFoundError as e:
        raise RuntimeError("PyMuPDF is not installed. Run: pip install pymupdf") from e

    doc = fitz.open(stream=file_bytes, filetype="pdf")
    try:
        # page.get_text() can return empty string for image-only pages.
        text = "\n".join((page.get_text() or "").strip() for page in doc).strip()
    finally:
        doc.close()
    if not text:
        raise RuntimeError(
            "No extractable text found in this PDF. If it's scanned/image-based, try an OCR PDF."
        )
    return text


def analyze_text_with_claude(full_text: str) -> str:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Missing ANTHROPIC_API_KEY environment variable. Set it and restart the app."
        )

    try:
        from anthropic import Anthropic  # type: ignore
    except ModuleNotFoundError as e:
        raise RuntimeError("anthropic is not installed. Run: pip install anthropic") from e

    # Truncate to keep within model context limits.
    max_api_chars = int(os.environ.get("MAX_API_CHARS", "120000"))
    truncated_text = full_text[:max_api_chars]

    prompt = PROMPT_PREFIX + truncated_text

    client = Anthropic(api_key=api_key)
    resp = client.messages.create(
        model=os.environ.get("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest"),
        max_tokens=int(os.environ.get("MAX_OUTPUT_TOKENS", "1024")),
        temperature=float(os.environ.get("TEMPERATURE", "0")),
        messages=[{"role": "user", "content": prompt}],
    )

    out_text = "".join(
        part.text
        for part in getattr(resp, "content", [])
        if getattr(part, "type", "") == "text"
    )
    return out_text.strip() if out_text else str(resp).strip()


def parse_sections(model_output: str) -> Dict[str, str]:
    """
    Best-effort extraction of numbered sections from the model response.
    Falls back to returning the full output in the first card.
    """
    # Normalize whitespace to make regex boundaries more reliable.
    normalized = model_output.replace("\r\n", "\n").strip()

    sections: Dict[str, str] = {}
    for i, label in enumerate(SECTION_LABELS, start=1):
        next_label = SECTION_LABELS[i] if i < len(SECTION_LABELS) else None
        if next_label:
            next_pat = rf"{i+1}\)\s*{re.escape(next_label)}"
        else:
            next_pat = r"$"

        # Matches:
        # 1) COMPANY SNAPSHOT - ... (until 2) KEY FINANCIALS ...)
        pat = (
            rf"{i}\)\s*{re.escape(label)}"
            rf"(?:\s*-\s*)?"
            rf"(.*?)(?={next_pat})"
        )
        m = re.search(pat, normalized, flags=re.DOTALL | re.IGNORECASE)
        if m:
            sections[label] = m.group(1).strip()

    if len(sections) != len(SECTION_LABELS):
        sections = {SECTION_LABELS[0]: normalized}
        # Keep stable keys so templates won't crash.
        for label in SECTION_LABELS[1:]:
            sections[label] = ""

    return sections


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))


@app.get("/")
def index() -> str:
    return render_template("index.html")


@app.post("/analyze")
def analyze() -> str:
    file = request.files.get("pdf")
    if not file or not file.filename:
        return render_template("results.html", error="No PDF file provided.", filename=None, sections=None)  # type: ignore[arg-type]

    filename = file.filename
    content_type = (file.mimetype or "").lower()

    if "pdf" not in content_type and not filename.lower().endswith(".pdf"):
        return render_template(
            "results.html",
            error="Please upload a valid PDF file.",
            filename=filename,
            sections=None,  # type: ignore[arg-type]
        )

    file_bytes = file.read()
    if not file_bytes:
        return render_template(
            "results.html",
            error="Uploaded file was empty.",
            filename=filename,
            sections=None,  # type: ignore[arg-type]
        )

    try:
        extracted_text = extract_pdf_text(file_bytes)
        model_output = analyze_text_with_claude(extracted_text)
        sections = parse_sections(model_output)
    except Exception as e:  # noqa: BLE001 - return user-friendly errors
        return render_template(
            "results.html",
            error=str(e),
            filename=filename,
            sections=None,  # type: ignore[arg-type]
        )

    return render_template(
        "results.html",
        error=None,
        filename=filename,
        sections=sections,
    )


if __name__ == "__main__":
    # For local development.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=True)

