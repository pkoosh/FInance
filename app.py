from __future__ import annotations

import os
import re
from typing import Dict, List, Tuple

from flask import Flask, render_template, request

# --- Document types (form values must match index.html) ---
DOC_FINANCIAL = "financial_report"
DOC_EARNINGS = "earnings_call"
DOC_DEAL = "deal_document"
DOC_SPORTS = "sports_franchise"
DOC_REAL_ESTATE = "real_estate"
DOC_GENERAL = "general_document"

DEFAULT_DOC_TYPE = DOC_FINANCIAL

ALLOWED_DOC_TYPES = {
    DOC_FINANCIAL,
    DOC_EARNINGS,
    DOC_DEAL,
    DOC_SPORTS,
    DOC_REAL_ESTATE,
    DOC_GENERAL,
}

# Prompt prefix per type (each ends with DOCUMENT TEXT:\n)
PROMPTS: Dict[str, str] = {
    DOC_FINANCIAL: (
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
    ),
    DOC_EARNINGS: (
        "You are an expert financial analyst. This is an earnings call transcript. Analyze it and extract exactly: "
        "1) FORWARD GUIDANCE - management outlook, ranges, and timeframes; use numbers and quotes where present "
        "2) MANAGEMENT TONE - confident, cautious, or evasive and why; cite specific language "
        "3) KEY METRICS MENTIONED - revenue, margins, EPS, guidance, and other KPIs; numbers only "
        "4) ANALYST Q&A HIGHLIGHTS - top questions and management answers with specifics "
        "5) SURPRISES VS EXPECTATIONS - beats/misses, changes vs prior guidance or consensus; use data "
        "6) VERDICT - one paragraph: the single most important takeaway from this call. "
        "Be concise. Use numbers. No generic statements.\n\n"
        "DOCUMENT TEXT:\n"
    ),
    DOC_DEAL: (
        "You are an expert M&A analyst. This is a deal / CIM-style document. Analyze it and extract exactly: "
        "1) BUSINESS OVERVIEW - what the business does, customers, geography, positioning "
        "2) EBITDA AND MARGINS - EBITDA, margins, adjustments; numbers only where possible "
        "3) REVENUE BREAKDOWN - segments, mix, concentration; use numbers "
        "4) GROWTH TRAJECTORY - historical and projected growth; cite figures "
        "5) RED FLAGS - top issues with specific data "
        "6) DEAL RISKS - execution, market, legal, integration, financing "
        "7) ACQUISITION VERDICT - one paragraph investment view on this deal. "
        "Be concise. Use numbers. No generic statements.\n\n"
        "DOCUMENT TEXT:\n"
    ),
    DOC_SPORTS: (
        "You are an expert sports business analyst. Analyze this franchise-related document and extract exactly: "
        "1) FRANCHISE OVERVIEW - team/league, market, history, competitive position "
        "2) REVENUE STREAMS - tickets, media, merchandise, sponsorships; use numbers "
        "3) MARKET SIZE - DMA, fan base, demographics; cite data "
        "4) KEY FINANCIAL METRICS - revenue, EBITDA, debt, valuations mentioned; numbers only "
        "5) RISKS - top material risks with specifics "
        "6) INVESTMENT VERDICT - one paragraph on the investment case. "
        "Be concise. Use numbers. No generic statements.\n\n"
        "DOCUMENT TEXT:\n"
    ),
    DOC_REAL_ESTATE: (
        "You are an expert real estate analyst. Analyze this property document and extract exactly: "
        "1) PROPERTY OVERVIEW - asset type, location, size, tenants, strategy "
        "2) NOI - net operating income; numbers only "
        "3) CAP RATE - going-in and/or exit cap if stated; numbers only "
        "4) OCCUPANCY RATE - current and trend; numbers only "
        "5) DEBT STRUCTURE - LTV, rates, maturity, covenants; use specifics "
        "6) RISKS - market, tenant, refinancing, capex; with data "
        "7) INVESTMENT VERDICT - one paragraph investment view. "
        "Be concise. Use numbers. No generic statements.\n\n"
        "DOCUMENT TEXT:\n"
    ),
    DOC_GENERAL: (
        "You are an expert analyst. Analyze this document and extract exactly: "
        "1) MAIN TOPIC - what the document is primarily about "
        "2) KEY POINTS - bullet-style facts and arguments with specifics "
        "3) IMPORTANT DATA - numbers, dates, names that matter "
        "4) CONCLUSIONS - what the document implies or concludes "
        "5) ACTION ITEMS - concrete next steps if any; else state none identified "
        "Be concise. Use numbers where applicable. No generic statements.\n\n"
        "DOCUMENT TEXT:\n"
    ),
}

# Regex labels must match the numbered headings in PROMPTS (uppercase for parsing).
SECTION_LABELS_BY_TYPE: Dict[str, List[str]] = {
    DOC_FINANCIAL: [
        "COMPANY SNAPSHOT",
        "KEY FINANCIALS",
        "WHAT IMPROVED",
        "WHAT DETERIORATED",
        "TOP RISKS",
        "MANAGEMENT TONE",
        "ANALYST VERDICT",
    ],
    DOC_EARNINGS: [
        "FORWARD GUIDANCE",
        "MANAGEMENT TONE",
        "KEY METRICS MENTIONED",
        "ANALYST Q&A HIGHLIGHTS",
        "SURPRISES VS EXPECTATIONS",
        "VERDICT",
    ],
    DOC_DEAL: [
        "BUSINESS OVERVIEW",
        "EBITDA AND MARGINS",
        "REVENUE BREAKDOWN",
        "GROWTH TRAJECTORY",
        "RED FLAGS",
        "DEAL RISKS",
        "ACQUISITION VERDICT",
    ],
    DOC_SPORTS: [
        "FRANCHISE OVERVIEW",
        "REVENUE STREAMS",
        "MARKET SIZE",
        "KEY FINANCIAL METRICS",
        "RISKS",
        "INVESTMENT VERDICT",
    ],
    DOC_REAL_ESTATE: [
        "PROPERTY OVERVIEW",
        "NOI",
        "CAP RATE",
        "OCCUPANCY RATE",
        "DEBT STRUCTURE",
        "RISKS",
        "INVESTMENT VERDICT",
    ],
    DOC_GENERAL: [
        "MAIN TOPIC",
        "KEY POINTS",
        "IMPORTANT DATA",
        "CONCLUSIONS",
        "ACTION ITEMS",
    ],
}

# Display titles for results cards (order matches SECTION_LABELS_BY_TYPE)
SECTION_DISPLAY_TITLES: Dict[str, List[str]] = {
    DOC_FINANCIAL: [
        "Company Snapshot",
        "Key Financials",
        "What Improved",
        "What Deteriorated",
        "Top Risks",
        "Management Tone",
        "Analyst Verdict",
    ],
    DOC_EARNINGS: [
        "Forward Guidance",
        "Management Tone",
        "Key Metrics Mentioned",
        "Analyst Q&A Highlights",
        "Surprises vs Expectations",
        "Verdict",
    ],
    DOC_DEAL: [
        "Business Overview",
        "EBITDA & Margins",
        "Revenue Breakdown",
        "Growth Trajectory",
        "Red Flags",
        "Deal Risks",
        "Acquisition Verdict",
    ],
    DOC_SPORTS: [
        "Franchise Overview",
        "Revenue Streams",
        "Market Size",
        "Key Financial Metrics",
        "Risks",
        "Investment Verdict",
    ],
    DOC_REAL_ESTATE: [
        "Property Overview",
        "NOI",
        "Cap Rate",
        "Occupancy Rate",
        "Debt Structure",
        "Risks",
        "Investment Verdict",
    ],
    DOC_GENERAL: [
        "Main Topic",
        "Key Points",
        "Important Data",
        "Conclusions",
        "Action Items",
    ],
}

# Default max characters sent to the model (after intelligent truncation for financial docs).
_DEFAULT_MAX_API_CHARS = 120000

# Budget when merging MD&A, financials, and risk sections (must sum to 1.0).
_FIN_BUDGET_MDA = 0.42
_FIN_BUDGET_FINANCIALS = 0.38
_FIN_BUDGET_RISK = 0.20

def _next_item_boundary(text: str, min_offset: int = 40) -> int:
    """Find index of the next SEC-style ITEM heading after min_offset, or end of text."""
    if len(text) <= min_offset:
        return len(text)
    sub = text[min_offset:]
    # Next line that starts a new ITEM (avoids cutting inside a line).
    m = re.search(r"(?i)(?:\n)\s*ITEM\s+\d+[A-Z]?\s*\.?", sub)
    if not m:
        return len(text)
    return min_offset + m.start()


def _extract_from_header(text: str, header_patterns: List[str]) -> str:
    """
    Take text from matching headers through the next ITEM section break.
    Tries every regex match and keeps the longest chunk (reduces TOC false positives).
    """
    norm = text.replace("\r\n", "\n")
    best = ""
    for pat in header_patterns:
        for m in re.finditer(pat, norm, re.IGNORECASE | re.MULTILINE):
            chunk = norm[m.start() :]
            end = _next_item_boundary(chunk, min_offset=40)
            cand = chunk[:end].strip()
            if len(cand) > len(best):
                best = cand
    return best


def _truncate_chunk(s: str, max_len: int) -> str:
    if max_len <= 0 or not s:
        return ""
    if len(s) <= max_len:
        return s
    return s[:max_len].rstrip() + "\n\n[…section truncated for length…]"


def truncate_text_for_api(full_text: str, doc_type: str) -> str:
    """
    If text exceeds MAX_API_CHARS, shrink it. For financial filings (10-K, 10-Q, proxy),
    prefer MD&A, financial statements, and risk factors over a blind head cut.
    """
    max_chars = int(os.environ.get("MAX_API_CHARS", str(_DEFAULT_MAX_API_CHARS)))
    if len(full_text) <= max_chars:
        return full_text

    if doc_type != DOC_FINANCIAL:
        # Generic: beginning (most metadata/summary) + tail (often exhibits/notes).
        head = int(max_chars * 0.62)
        tail = max_chars - head - 120
        if tail < 8000:
            return full_text[:max_chars]
        intro = full_text[:head]
        outro = full_text[-tail:] if tail > 0 else ""
        return (
            intro
            + "\n\n---\n[Document truncated: middle omitted for length. "
            "Beginning and end of file follow.]\n---\n\n"
            + outro
        )

    # Financial / proxy-style: prioritize MD&A, financial statements, risk factors.
    mda_patterns = [
        r"(?i)ITEM\s+7\s*[.\s]*\s*MANAGEMENT['\u2019]S\s+DISCUSSION\s+AND\s+ANALYSIS",
        r"(?i)ITEM\s+7\s*[.\s]",
        r"(?i)MANAGEMENT['\u2019]S\s+DISCUSSION\s+AND\s+ANALYSIS",
        r"(?i)\bMD&A\b",
    ]
    fin_patterns = [
        r"(?i)ITEM\s+8\s*[.\s]*\s*FINANCIAL\s+STATEMENTS",
        r"(?i)ITEM\s+8\s*[.\s]",
        r"(?i)FINANCIAL\s+STATEMENTS\s+AND\s+SUPPLEMENTARY\s+DATA",
        r"(?i)CONSOLIDATED\s+STATEMENTS?\s+OF\s+(?:OPERATIONS|INCOME|COMPREHENSIVE)",
        r"(?i)CONSOLIDATED\s+BALANCE\s+SHEETS?",
    ]
    risk_patterns = [
        r"(?i)ITEM\s+1A\s*[.\s]*\s*RISK\s+FACTORS",
        r"(?i)ITEM\s+1A\s*[.\s]",
        r"(?i)RISK\s+FACTORS",
    ]

    mda = _extract_from_header(full_text, mda_patterns)
    fin = _extract_from_header(full_text, fin_patterns)
    risk = _extract_from_header(full_text, risk_patterns)

    # Proxy / alternate labels: try if core sections are thin.
    if len(mda) < 800:
        mda_alt = _extract_from_header(
            full_text,
            [
                r"(?i)EXECUTIVE\s+COMPENSATION",
                r"(?i)COMPENSATION\s+DISCUSSION\s+AND\s+ANALYSIS",
                r"(?i)CERTAIN\s+RELATIONSHIPS\s+AND\s+RELATED\s+TRANSACTIONS",
            ],
        )
        if len(mda_alt) > len(mda):
            mda = mda_alt
    if len(fin) < 800:
        fin_alt = _extract_from_header(
            full_text,
            [
                r"(?i)AUDIT\s+COMMITTEE\s+(?:REPORT|MATTERS)",
                r"(?i)PRINCIPAL\s+ACCOUNTING\s+FIRM\s+FEES",
                r"(?i)PROPOSAL\s+[0-9]+\s+—",
            ],
        )
        if len(fin_alt) > len(fin):
            fin = fin_alt

    parts: List[str] = []
    if mda:
        parts.append("=== EXCERPT: MD&A / DISCUSSION (prioritized) ===\n" + mda)
    if fin:
        parts.append(
            "=== EXCERPT: FINANCIAL STATEMENTS / ITEM 8 (prioritized) ===\n" + fin
        )
    if risk:
        parts.append("=== EXCERPT: RISK FACTORS / ITEM 1A (prioritized) ===\n" + risk)

    merged = "\n\n".join(parts).strip()
    if len(merged) < max_chars * 0.15:
        # Could not locate sections; fall back to head + tail.
        head = int(max_chars * 0.62)
        tail = max_chars - head - 120
        if tail < 8000:
            return full_text[:max_chars]
        return (
            full_text[:head]
            + "\n\n---\n[Document truncated: structured sections not found; "
            "showing start and end of file.]\n---\n\n"
            + full_text[-tail:]
        )

    if len(merged) <= max_chars:
        return (
            "[Note: Full PDF exceeded analysis length limit; text below is built from "
            "MD&A, financial statements, and risk-factor sections where detected.]\n\n"
            + merged
        )

    # Proportional shrink: preserve all three buckets when possible.
    b_mda = int(max_chars * _FIN_BUDGET_MDA)
    b_fin = int(max_chars * _FIN_BUDGET_FINANCIALS)
    b_risk = max_chars - b_mda - b_fin - 400
    if b_risk < 0:
        b_risk = 0

    out: List[str] = []
    if mda:
        out.append(
            "=== EXCERPT: MD&A (truncated) ===\n" + _truncate_chunk(mda, b_mda)
        )
    if fin:
        out.append(
            "=== EXCERPT: FINANCIAL STATEMENTS (truncated) ===\n"
            + _truncate_chunk(fin, b_fin)
        )
    if risk:
        out.append(
            "=== EXCERPT: RISK FACTORS (truncated) ===\n" + _truncate_chunk(risk, b_risk)
        )

    merged2 = "\n\n".join(out).strip()
    if len(merged2) > max_chars:
        merged2 = merged2[: max_chars - 80].rstrip() + "\n\n[…truncated…]"

    return (
        "[Note: Full PDF exceeded analysis length; excerpts below prioritize MD&A, "
        "financial statements, and risk factors.]\n\n"
        + merged2
    )


def friendly_error_message(exc: BaseException) -> str:
    """Map exceptions to user-facing copy (no raw stack traces or HTTP codes)."""
    # Our code raises RuntimeError only with user-facing messages (including wrapped API errors).
    if isinstance(exc, RuntimeError):
        return str(exc)

    msg = str(exc).lower()
    err_type = type(exc).__name__.lower()

    if "timeout" in msg or "timed out" in msg:
        return (
            "The request took too long and timed out. Try a smaller PDF or wait a moment and try again."
        )
    if "connection" in msg or "network" in msg or "resolve" in msg:
        return (
            "We couldn’t reach the analysis service. Check your internet connection and try again."
        )
    if "429" in msg or ("rate" in msg and "limit" in msg):
        return (
            "The service is temporarily busy. Please wait a minute and try again."
        )
    if (
        "401" in msg
        or "403" in msg
        or "permission" in msg
        or ("invalid" in msg and "key" in msg)
    ):
        return (
            "There’s a problem with the API key or permissions. Verify ANTHROPIC_API_KEY and try again."
        )
    if "413" in msg or "too large" in msg or "request too large" in msg:
        return (
            "The document or request is too large for the service. Try a smaller PDF or split the file."
        )
    if ("context" in msg and "length" in msg) or ("token" in msg and "limit" in msg):
        return (
            "This document is too long for a single analysis. Try a shorter PDF or a smaller excerpt."
        )
    if "overloaded" in msg or "503" in msg:
        return (
            "The analysis service is temporarily unavailable. Please try again in a few minutes."
        )

    if "api" in err_type or "anthropic" in err_type.lower():
        return (
            "The analysis service returned an error. Please try again in a moment. "
            "If the file is very large, try a smaller PDF."
        )

    return (
        "Something went wrong while analyzing your PDF. Try again with a smaller file, "
        "or check your connection and API settings."
    )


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


def analyze_text_with_claude(full_text: str, doc_type: str) -> str:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError(
            "Missing ANTHROPIC_API_KEY environment variable. Set it and restart the app."
        )

    try:
        from anthropic import Anthropic  # type: ignore
    except ModuleNotFoundError as e:
        raise RuntimeError("anthropic is not installed. Run: pip install anthropic") from e

    prompt_prefix = PROMPTS.get(doc_type, PROMPTS[DOC_FINANCIAL])

    truncated_text = truncate_text_for_api(full_text, doc_type)

    prompt = prompt_prefix + truncated_text

    client = Anthropic(api_key=api_key)
    try:
        resp = client.messages.create(
            model=os.environ.get("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest"),
            max_tokens=int(os.environ.get("MAX_OUTPUT_TOKENS", "2048")),
            temperature=float(os.environ.get("TEMPERATURE", "0")),
            messages=[{"role": "user", "content": prompt}],
        )
    except Exception as e:
        raise RuntimeError(friendly_error_message(e)) from e

    out_text = "".join(
        part.text
        for part in getattr(resp, "content", [])
        if getattr(part, "type", "") == "text"
    )
    return out_text.strip() if out_text else str(resp).strip()


def parse_sections(model_output: str, section_labels: List[str]) -> Dict[str, str]:
    """
    Best-effort extraction of numbered sections from the model response.
    Falls back to returning the full output in the first card.
    """
    normalized = model_output.replace("\r\n", "\n").strip()

    sections: Dict[str, str] = {}
    for i, label in enumerate(section_labels, start=1):
        next_label = section_labels[i] if i < len(section_labels) else None
        if next_label:
            next_pat = rf"{i+1}\)\s*{re.escape(next_label)}"
        else:
            next_pat = r"$"

        pat = (
            rf"{i}\)\s*{re.escape(label)}"
            rf"(?:\s*-\s*)?"
            rf"(.*?)(?={next_pat})"
        )
        m = re.search(pat, normalized, flags=re.DOTALL | re.IGNORECASE)
        if m:
            sections[label] = m.group(1).strip()

    if len(sections) != len(section_labels):
        sections = {section_labels[0]: normalized}
        for label in section_labels[1:]:
            sections[label] = ""

    return sections


def section_cards_for_template(doc_type: str) -> List[Tuple[str, str]]:
    """Pairs of (internal_key, display_title) for Jinja."""
    keys = SECTION_LABELS_BY_TYPE.get(doc_type, SECTION_LABELS_BY_TYPE[DOC_FINANCIAL])
    titles = SECTION_DISPLAY_TITLES.get(doc_type, SECTION_DISPLAY_TITLES[DOC_FINANCIAL])
    return list(zip(keys, titles))


def normalize_doc_type(raw: str | None) -> str:
    if not raw or raw not in ALLOWED_DOC_TYPES:
        return DEFAULT_DOC_TYPE
    return raw


DOC_TYPE_LABELS: Dict[str, str] = {
    DOC_FINANCIAL: "Financial Report (10-K/10-Q)",
    DOC_EARNINGS: "Earnings Call Transcript",
    DOC_DEAL: "Deal Document (CIM)",
    DOC_SPORTS: "Sports Franchise Report",
    DOC_REAL_ESTATE: "Real Estate Summary",
    DOC_GENERAL: "General Document",
}


def document_type_label_for(doc_type: str) -> str:
    return DOC_TYPE_LABELS.get(doc_type, doc_type)


app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = int(os.environ.get("MAX_UPLOAD_BYTES", str(20 * 1024 * 1024)))

LARGE_FILE_BYTES = 10 * 1024 * 1024


@app.errorhandler(413)
def request_entity_too_large(_e: object) -> tuple[str, int]:
    doc_label = document_type_label_for(DEFAULT_DOC_TYPE)
    html = render_template(
        "results.html",
        error=(
            "That file is larger than the maximum upload size allowed by the server. "
            "Try a smaller PDF, or ask your administrator to raise the upload limit."
        ),
        filename=None,
        sections=None,
        section_cards=None,
        document_type_label=doc_label,
    )
    return html, 413


@app.get("/")
def index() -> str:
    return render_template("index.html")


@app.post("/analyze")
def analyze() -> str:
    file = request.files.get("pdf")
    doc_type = normalize_doc_type(request.form.get("document_type"))
    doc_label = document_type_label_for(doc_type)

    if not file or not file.filename:
        return render_template(
            "results.html",
            error="Please choose a PDF file to upload.",
            filename=None,
            sections=None,
            section_cards=None,
            document_type_label=doc_label,
        )

    filename = file.filename
    content_type = (file.mimetype or "").lower()

    if "pdf" not in content_type and not filename.lower().endswith(".pdf"):
        return render_template(
            "results.html",
            error="That doesn’t look like a PDF. Please upload a file ending in .pdf.",
            filename=filename,
            sections=None,
            section_cards=None,
            document_type_label=doc_label,
        )

    file_bytes = file.read()
    if not file_bytes:
        return render_template(
            "results.html",
            error="That file appears to be empty. Choose a PDF with content and try again.",
            filename=filename,
            sections=None,
            section_cards=None,
            document_type_label=doc_label,
        )

    labels = SECTION_LABELS_BY_TYPE[doc_type]
    cards = section_cards_for_template(doc_type)

    try:
        extracted_text = extract_pdf_text(file_bytes)
        model_output = analyze_text_with_claude(extracted_text, doc_type)
        sections = parse_sections(model_output, labels)
    except Exception as e:  # noqa: BLE001 - return user-friendly errors
        return render_template(
            "results.html",
            error=friendly_error_message(e),
            filename=filename,
            sections=None,
            section_cards=None,
            document_type_label=doc_label,
        )

    return render_template(
        "results.html",
        error=None,
        filename=filename,
        sections=sections,
        section_cards=cards,
        document_type_label=doc_label,
    )


if __name__ == "__main__":
    # For local development.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=True)
