#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "docraptor>=3.1.0",
#     "pymupdf>=1.24",
# ]
# ///
"""Render an HTML file to PDF via DocRaptor (PrinceXML).

Run with any PEP 723–compliant runner (uv, pipx, hatch, pdm); deps resolve
from the metadata block above into a cached, isolated env.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import time
from pathlib import Path

import docraptor
import pymupdf

ARTIFACTS_ROOT = Path.home() / ".claude-artifacts" / "docraptor-html-pdf"
RETAIN_DAYS = 30


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="docraptor-html-pdf",
        description="Render an HTML file to PDF via DocRaptor.",
    )
    p.add_argument("html_file", type=Path, help="Path to the HTML file to render.")
    p.add_argument(
        "--test",
        action="store_true",
        help="DocRaptor test mode (free, watermarked, not metered against credits). Use during iteration.",
    )
    p.add_argument(
        "--referrer",
        default=None,
        metavar="URL",
        help="Base URL DocRaptor uses to resolve relative paths in the HTML "
        "(images, stylesheets, fonts). Required if the HTML uses relative URLs.",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output directory. Defaults to a content-hashed temp dir.",
    )
    p.add_argument(
        "--dump-text",
        action="store_true",
        help="Also emit per-page text + bounding boxes (page-NN.txt).",
    )
    return p.parse_args(argv)


def resolve_api_key() -> str:
    key = os.environ.get("DOCRAPTOR_API_KEY", "").strip()
    if not key:
        sys.exit(
            "error: $DOCRAPTOR_API_KEY is not set. "
            "Get a key from https://docraptor.com and export it before running this skill."
        )
    return key


def compute_out_dir(html_bytes: bytes, html_stem: str, override: Path | None) -> Path:
    if override is not None:
        out = override
    else:
        digest = hashlib.sha256(html_bytes).hexdigest()[:8]
        out = ARTIFACTS_ROOT / f"{html_stem}-{digest}"
    out.mkdir(parents=True, exist_ok=True)
    return out


def prune_stale(root: Path, retain_days: int) -> None:
    """Delete subdirs of `root` whose mtime is older than `retain_days` days.

    Only operates on the default artifacts root — never touches paths a user
    chose via --out, since those are theirs.
    """
    if not root.is_dir():
        return
    cutoff = time.time() - retain_days * 86400
    for entry in root.iterdir():
        try:
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            # Race with a concurrent render or a permission glitch — skip.
            continue


def render_pdf(
    html_str: str,
    api_key: str,
    test_mode: bool,
    referrer: str | None,
) -> bytes:
    api = docraptor.DocApi()
    api.api_client.configuration.username = api_key
    api.api_client.configuration.debug = False

    payload: dict = {
        "test": test_mode,
        "name": "docraptor-html-pdf",
        "document_type": "pdf",
        "document_content": html_str,
        "prince_options": {
            "javascript": True,
            "no_subset_fonts": True,
        },
    }
    if referrer:
        payload["referrer"] = referrer

    try:
        return api.create_doc(payload)
    except docraptor.rest.ApiException as e:
        body = getattr(e, "body", None) or ""
        if isinstance(body, bytes):
            body = body.decode("utf-8", errors="replace")
        sys.stderr.write(f"DocRaptor error (HTTP {e.status} {e.reason}):\n{body}\n")
        sys.exit(1)


def dump_text(doc: pymupdf.Document, out_dir: Path) -> list[Path]:
    paths: list[Path] = []
    for i, page in enumerate(doc, start=1):
        txt_path = out_dir / f"page-{i:02d}.txt"
        try:
            with txt_path.open("w", encoding="utf-8") as f:
                f.write(f"# page {i}  size={page.rect.width:.1f}x{page.rect.height:.1f}\n")
                for block in page.get_text("blocks"):
                    # block: (x0, y0, x1, y1, text, block_no, block_type)
                    x0, y0, x1, y1, text, *_ = block
                    text = text.rstrip("\n")
                    f.write(f"[{x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f}] {text!r}\n")
        except (OSError, RuntimeError, ValueError) as exc:
            # Per-page extraction failure must not kill the whole manifest —
            # stub the file, keep going, the caller still gets every TEXT: line.
            with txt_path.open("w", encoding="utf-8") as f:
                f.write(f"# page {i}: extraction failed: {type(exc).__name__}: {exc}\n")
        paths.append(txt_path)
    return paths


def main(argv: list[str]) -> int:
    args = parse_args(argv)

    if not args.html_file.is_file():
        sys.exit(f"error: HTML file not found: {args.html_file}")

    api_key = resolve_api_key()

    # Prune stale renders from the default artifacts root — but only when the
    # user is using that default. If they passed --out, we leave their tree alone.
    if args.out is None:
        prune_stale(ARTIFACTS_ROOT, RETAIN_DAYS)

    html_bytes = args.html_file.read_bytes()
    out_dir = compute_out_dir(html_bytes, args.html_file.stem, args.out)

    html_str = html_bytes.decode("utf-8")
    pdf_bytes = render_pdf(
        html_str,
        api_key,
        test_mode=args.test,
        referrer=args.referrer,
    )

    pdf_path = out_dir / "document.pdf"
    pdf_path.write_bytes(pdf_bytes)

    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        print(f"PDF: {pdf_path}")
        print(f"PAGES: {doc.page_count}")
        print(f"MODE: {'test' if args.test else 'production'}")
        if args.dump_text:
            for p in dump_text(doc, out_dir):
                print(f"TEXT: {p}")
    finally:
        doc.close()

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
