from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> None:
    pdf_path = Path("test.pdf")

    try:
        import fitz  # type: ignore
    except ModuleNotFoundError as e:
        raise SystemExit(
            "PyMuPDF (fitz) is not installed. Run: pip install pymupdf"
        ) from e

    try:
        from anthropic import Anthropic  # type: ignore
    except ModuleNotFoundError as e:
        raise SystemExit(
            "anthropic is not installed. Run: pip install anthropic"
        ) from e

    if not pdf_path.exists():
        raise SystemExit(f"PDF not found: {pdf_path.resolve()}")

    doc = fitz.open(str(pdf_path))

    # If the PDF is encrypted, try authenticating with an empty password.
    if getattr(doc, "needs_pass", False):
        try:
            ok = doc.authenticate("")
            if ok in (0, False):
                raise SystemExit("Encrypted PDF; unable to decrypt with empty password.")
        except Exception as e:
            raise SystemExit(f"Encrypted PDF; failed to decrypt: {e}") from e

    text_chunks: list[str] = []
    for page in doc:
        page_text = page.get_text() or ""
        text_chunks.append(page_text)

    full_text = "\n".join(text_chunks)

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise SystemExit(
            "Missing ANTHROPIC_API_KEY environment variable. "
            "Set it to your Anthropic API key, then re-run."
        )

    # Truncate to keep within model context limits.
    # You can override this with MAX_API_CHARS if needed.
    max_api_chars = int(os.environ.get("MAX_API_CHARS", "120000"))
    truncated_text = full_text[:max_api_chars]

    prompt = (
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
        f"{truncated_text}"
    )

    client = Anthropic(api_key=api_key)
    resp = client.messages.create(
        model=os.environ.get("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest"),
        max_tokens=int(os.environ.get("MAX_OUTPUT_TOKENS", "1024")),
        temperature=float(os.environ.get("TEMPERATURE", "0")),
        messages=[{"role": "user", "content": prompt}],
    )

    # Anthropic returns a structured message; join any text parts.
    out_text = "".join(
        part.text for part in getattr(resp, "content", []) if getattr(part, "type", "") == "text"
    )
    if not out_text:
        # Fallback: print the whole response if content parsing differs by SDK version.
        out_text = str(resp)

    sys.stdout.write(out_text)


if __name__ == "__main__":
    main()
