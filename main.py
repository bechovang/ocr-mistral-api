"""
Batch OCR: PDF -> Mistral OCR -> Markdown .txt (one .txt per PDF).

Pipeline per PDF:
    input/<name>.pdf
        -> already in output/ ?  => skip
        -> files.upload(purpose="ocr")
        -> get_signed_url()
        -> ocr.process()
        -> join pages[].markdown with "===== PAGE N =====" markers
        -> output/<name>.txt
        -> cleanup: files.delete()

On failure the PDF is moved to failed/ so it doesn't block the batch.
Env vars (from .env):
    MISTRAL_API_KEY   required
    MISTRAL_OCR_MODEL optional, default mistral-ocr-latest
"""

import os
import sys
import shutil
from pathlib import Path

import httpx
from dotenv import load_dotenv
from mistralai import Mistral, models

# --------------------------------------------------------------------------
# Constant paths
# --------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "input"
OUTPUT_DIR = BASE_DIR / "output"
FAILED_DIR = BASE_DIR / "failed"

PAGE_MARKER = "===== PAGE {n} ====="

# Mistral OCR endpoint. Called directly via httpx so we can read the
# X-RateLimit-* response headers (the SDK loses them when unmarshalling).
OCR_ENDPOINT = "https://api.mistral.ai/v1/ocr"

# override=True: a stale MISTRAL_API_KEY already present in the shell would
# otherwise shadow the one in .env (dotenv doesn't override by default).
load_dotenv(BASE_DIR / ".env", override=True)

API_KEY = os.getenv("MISTRAL_API_KEY")
MODEL = os.getenv("MISTRAL_OCR_MODEL", "mistral-ocr-latest")

if not API_KEY:
    sys.exit("MISTRAL_API_KEY not set. Check your .env file.")


def ensure_dirs() -> None:
    for d in (INPUT_DIR, OUTPUT_DIR, FAILED_DIR):
        d.mkdir(parents=True, exist_ok=True)


def extract_rate_limit(headers: httpx.Headers) -> dict:
    """Pull the X-RateLimit-* response headers into a readable dict."""
    out = {}
    for key, val in headers.items():
        if key.lower().startswith("x-ratelimit"):
            pretty = key[2:]  # strip the leading "X-" for readability
            out[pretty] = val
    return out


def format_rate_limit(rl: dict) -> str:
    if not rl:
        return "(no rate-limit headers received)"
    return ", ".join(f"{k}={v}" for k, v in rl.items())


def ocr_one_pdf(client: Mistral, pdf_path: Path) -> tuple[str, dict]:
    """Upload a PDF, OCR it, return (joined Markdown text, rate-limit headers)."""
    file_id = None
    try:
        # 1) Upload the PDF
        uploaded = client.files.upload(
            file=models.File(
                file_name=pdf_path.name,
                content=pdf_path.read_bytes(),
                content_type="application/pdf",
            ),
            purpose="ocr",
        )
        file_id = uploaded.id

        # 2) Get a signed URL for the uploaded file
        signed = client.files.get_signed_url(file_id=file_id)
        signed_url = signed.url

        # 3) Run OCR via raw httpx POST so we keep the rate-limit headers.
        #    The current /v1/ocr schema wants document as a chunk object
        #    DocumentURLChunk: {"document_url": url, "type": "document_url"}.
        http_res = httpx.post(
            OCR_ENDPOINT,
            headers={"Authorization": f"Bearer {API_KEY}"},
            json={
                "model": MODEL,
                "document": {
                    "type": "document_url",
                    "document_url": signed_url,
                },
                "include_image_base64": False,
            },
            timeout=300.0,
        )
        http_res.raise_for_status()
        data = http_res.json()
        rate_limit = extract_rate_limit(http_res.headers)

        # 4) Join pages with markers. Keep Mistral's Markdown as-is
        #    (do NOT strip Markdown, otherwise math/layout is lost).
        parts = [
            PAGE_MARKER.format(n=i + 1) + "\n" + page["markdown"].strip()
            for i, page in enumerate(data["pages"])
        ]
        return "\n\n\n".join(parts), rate_limit

    finally:
        # 5) Always clean the uploaded file from Mistral
        if file_id:
            try:
                client.files.delete(file_id=file_id)
            except Exception as exc:  # noqa: BLE001 - cleanup must not raise
                print(f"    [warn] failed to delete uploaded file {file_id}: {exc}")


def process_all(client: Mistral) -> None:
    ensure_dirs()
    pdf_files = sorted(INPUT_DIR.glob("*.pdf"))
    if not pdf_files:
        print("No PDFs found in input/. Drop some files in there and rerun.")
        return

    print(f"Found {len(pdf_files)} PDF(s). Model: {MODEL}\n")

    ok = skipped = failed = 0
    for pdf in pdf_files:
        out_path = OUTPUT_DIR / (pdf.stem + ".txt")

        # Skip if already processed
        if out_path.exists():
            print(f"[skip ] {pdf.name} -> already exists in output/")
            skipped += 1
            continue

        print(f"[ocr  ] {pdf.name} ...", flush=True)
        try:
            text, rate_limit = ocr_one_pdf(client, pdf)
            out_path.write_text(text, encoding="utf-8")
            print(f"  -> wrote {out_path.name} ({len(text)} chars, {text.count('===== PAGE')} pages)")
            print(f"  -> rate-limit: {format_rate_limit(rate_limit)}")
            ok += 1
        except Exception as exc:  # noqa: BLE001 - per-file failure must continue batch
            failed += 1
            print(f"  [FAIL] {pdf.name}: {exc}")
            try:
                dest = FAILED_DIR / pdf.name
                shutil.move(str(pdf), str(dest))
                print(f"  -> moved to failed/{pdf.name}")
            except Exception as move_exc:  # noqa: BLE001
                print(f"  [warn] could not move {pdf.name} to failed/: {move_exc}")

    print(
        f"\nDone. ok={ok} skipped={skipped} failed={failed} "
        f"(total {len(pdf_files)})"
    )


def main() -> None:
    client = Mistral(api_key=API_KEY)
    process_all(client)


if __name__ == "__main__":
    main()