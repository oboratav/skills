#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Render a ZPL label to PNG (or PDF) via the Labelary API.

Stdlib only — no third-party packages. Run with any PEP 723–compliant
runner (uv, pipx, hatch, pdm) or directly with `python3`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ARTIFACTS_ROOT = Path.home() / ".claude-artifacts" / "labelary-zpl"
RETAIN_DAYS = 30
API_BASE = "https://api.labelary.com/v1/printers"
VALID_DPMM = (6, 8, 12, 24)
VALID_ROTATION = (0, 90, 180, 270)


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="labelary-zpl",
        description="Render a ZPL label to PNG (or PDF) via the Labelary API.",
    )
    p.add_argument("zpl_file", type=Path, help="Path to the ZPL file to render.")
    p.add_argument(
        "--dpmm",
        type=int,
        default=8,
        choices=VALID_DPMM,
        help="Print density in dots/mm (6=152dpi, 8=203dpi, 12=300dpi, 24=600dpi). Default 8.",
    )
    p.add_argument("--width", type=float, default=4.0, help="Label width in inches. Default 4.")
    p.add_argument("--height", type=float, default=6.0, help="Label height in inches. Default 6.")
    p.add_argument(
        "--index",
        type=int,
        default=0,
        help="Which label to render (0-based) for multi-label ZPL. PNG only. Default 0.",
    )
    p.add_argument(
        "--pdf",
        action="store_true",
        help="Render to PDF instead of PNG. Renders ALL labels in the ZPL as one multi-page PDF.",
    )
    p.add_argument(
        "--rotation",
        type=int,
        default=0,
        choices=VALID_ROTATION,
        help="Rotate the rendered label by N degrees. Default 0.",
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
        help="Also emit a text analysis: ZPL field map (coords + content) and linter warnings.",
    )
    return p.parse_args(argv)


def compute_out_dir(zpl_bytes: bytes, sig: str, stem: str, override: Path | None) -> Path:
    if override is not None:
        out = override
    else:
        digest = hashlib.sha256(zpl_bytes + sig.encode("utf-8")).hexdigest()[:8]
        out = ARTIFACTS_ROOT / f"{stem}-{digest}"
    out.mkdir(parents=True, exist_ok=True)
    return out


def prune_stale(root: Path, retain_days: int) -> None:
    """Delete subdirs of `root` older than `retain_days`. Default root only."""
    if not root.is_dir():
        return
    cutoff = time.time() - retain_days * 86400
    for entry in root.iterdir():
        try:
            if entry.is_dir() and entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            continue


def render_label(
    zpl: str,
    dpmm: int,
    width: float,
    height: float,
    index: int,
    want_pdf: bool,
    rotation: int,
) -> tuple[bytes, dict]:
    url = f"{API_BASE}/{dpmm}dpmm/labels/{width:g}x{height:g}/"
    if not want_pdf:
        url += f"{index}/"

    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Linter": "ON",
    }
    if want_pdf:
        headers["Accept"] = "application/pdf"
    if rotation:
        headers["X-Rotation"] = str(rotation)

    req = urllib.request.Request(
        url, data=zpl.encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read()
            meta = {
                "total": resp.headers.get("X-Total-Count"),
                "warnings": resp.headers.get("X-Warnings"),
                "content_type": resp.headers.get("Content-Type", ""),
            }
            return body, meta
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace").strip()
        sys.stderr.write(
            f"Labelary error (HTTP {e.code} {e.reason}):\n{detail or '(no body)'}\n"
        )
        sys.exit(1)
    except urllib.error.URLError as e:
        sys.stderr.write(f"Network error reaching Labelary: {e.reason}\n")
        sys.exit(1)


def png_dimensions(body: bytes) -> tuple[int, int] | None:
    if len(body) < 24 or body[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width = int.from_bytes(body[16:20], "big")
    height = int.from_bytes(body[20:24], "big")
    return width, height


# ZPL commands that set the active field origin.
_ORIGIN_CODES = {"^FO", "^FT"}
# Barcode command prefixes worth surfacing in the analysis.
_BARCODE_CODES = {
    "^BC", "^B3", "^BQ", "^B8", "^BE", "^B7", "^B2", "^B1", "^B0", "^BX", "^BD",
}


def analyze_zpl(zpl: str, meta: dict, out_dir: Path, dpmm: int) -> Path:
    """Write a coordinate-aware field map of the ZPL plus any linter warnings.

    ZPL positions are explicit in the source (^FO/^FT x,y in dots), so this is
    the text-based counterpart to reading the rendered image: it tells you what
    is placed where without needing to see the picture.
    """
    path = out_dir / "analysis.txt"
    dots_per_in = dpmm * 25.4

    # Tokenize into (command, params) pairs. A command is ^ or ~ + 2 chars,
    # params run until the next ^ or ~.
    tokens = re.findall(r"([\^~][A-Za-z0-9]{2})([^\^~]*)", zpl)

    fields: list[str] = []
    cur: tuple[int, int] | None = None
    for raw_code, rest in tokens:
        code = raw_code[0] + raw_code[1:].upper()
        rest = rest.strip()
        if code in _ORIGIN_CODES:
            parts = rest.split(",")
            try:
                x = int(parts[0])
                y = int(parts[1]) if len(parts) > 1 and parts[1] else 0
                cur = (x, y)
            except (ValueError, IndexError):
                cur = None
        elif code == "^FD":
            x, y = cur if cur else (-1, -1)
            fields.append(f"[{x},{y}] FD {rest!r}")
        elif code == "^GB":
            x, y = cur if cur else (-1, -1)
            fields.append(f"[{x},{y}] GB box(w,h,thick)={rest}")
        elif code in _BARCODE_CODES:
            x, y = cur if cur else (-1, -1)
            fields.append(f"[{x},{y}] {code[1:]} barcode {rest}")

    with path.open("w", encoding="utf-8") as f:
        f.write(f"# ZPL analysis  dpmm={dpmm}  ({dots_per_in:.0f} dots/inch)\n")
        f.write(f"# coordinates in dots: 1 mm = {dpmm} dots, 1 inch = {dots_per_in:.0f} dots\n")
        f.write(f"# total labels in source: {meta.get('total') or '?'}\n\n")

        warnings = (meta.get("warnings") or "").strip()
        f.write("## linter warnings\n")
        if not warnings:
            f.write("(none)\n\n")
        else:
            try:
                parsed = json.loads(warnings)
                f.write(json.dumps(parsed, indent=2, ensure_ascii=False) + "\n\n")
            except (json.JSONDecodeError, TypeError):
                f.write(warnings + "\n\n")

        f.write("## field map (origin coords + content)\n")
        if not fields:
            f.write("(no positioned fields parsed)\n")
        else:
            f.write("\n".join(fields) + "\n")
    return path


def main(argv: list[str]) -> int:
    args = parse_args(argv)

    if not args.zpl_file.is_file():
        sys.exit(f"error: ZPL file not found: {args.zpl_file}")

    if args.out is None:
        prune_stale(ARTIFACTS_ROOT, RETAIN_DAYS)

    zpl_bytes = args.zpl_file.read_bytes()
    sig = f"{args.dpmm}|{args.width:g}x{args.height:g}|{args.index}|pdf={args.pdf}|rot={args.rotation}"
    out_dir = compute_out_dir(zpl_bytes, sig, args.zpl_file.stem, args.out)

    zpl_str = zpl_bytes.decode("utf-8")
    body, meta = render_label(
        zpl_str,
        dpmm=args.dpmm,
        width=args.width,
        height=args.height,
        index=args.index,
        want_pdf=args.pdf,
        rotation=args.rotation,
    )

    ext = "pdf" if args.pdf else "png"
    art_path = out_dir / f"label.{ext}"
    art_path.write_bytes(body)

    # Manifest (always print the artifact path first so the caller can read it
    # even if the optional analysis step fails).
    print(f"{'PDF' if args.pdf else 'IMAGE'}: {art_path}")
    print(f"FORMAT: {ext}")
    print(f"LABELS: {meta.get('total') or '?'}")
    if not args.pdf:
        dims = png_dimensions(body)
        if dims:
            print(f"SIZE: {dims[0]}x{dims[1]}px")
        print(f"INDEX: {args.index}")
    print(f"ROTATION: {args.rotation}")
    warnings = (meta.get("warnings") or "").strip()
    print(f"WARNINGS: {'yes — see analysis (run with --dump-text)' if warnings else 'none'}")

    if args.dump_text:
        analysis = analyze_zpl(zpl_str, meta, out_dir, args.dpmm)
        print(f"ANALYSIS: {analysis}")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
