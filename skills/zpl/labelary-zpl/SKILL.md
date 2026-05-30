---
name: labelary-zpl
description: Render a ZPL II (Zebra) label to an image via the Labelary API so the agent can verify label layout and content — element positions, barcodes, text, fonts, and sizing. Use whenever asked to create, review, debug, or iterate on ZPL labels, shipping labels, or barcode label templates — anything where the printed label's layout matters.
license: MIT
allowed-tools: Read, Bash
metadata:
  author: Ömer Boratav
  homepage: https://github.com/oboratav/skills
---

# labelary-zpl

Renders a ZPL label to PNG (or PDF) via the free [Labelary](https://labelary.com) API and writes it to a temp dir so you can inspect it. The rendered image is your verification artifact: open it to check the label against what the user asked for. ZPL is fiddly and unforgiving — "it looks right in the source" is not the same as "it prints right," so always render and look.

> **Two ways to verify, use both.** (1) **Visual** — open the rendered PNG/PDF; on agents with multimodal image/PDF reading (e.g. Claude Code's `Read`), inspect it directly. (2) **Text/geometry** — `--dump-text` emits a coordinate-aware field map parsed from the ZPL plus Labelary's linter warnings. ZPL element positions are explicit integers in the source, so the field map tells you *what is placed where* even on text-only agents, and is the precise tool for "did this field move / overlap / fall off the label?"

## Prerequisites

**No API key needed.** Labelary's public API is free (rate-limited to a few requests/second — see error notes). The skill needs only a way to run its bundled Python script:

- **A PEP 723–compliant runner** on `PATH` — probe with `command -v uv pipx hatch pdm` and use the first match.
- **…or just `python3`.** This script has **zero third-party dependencies** (standard library only), so any Python 3.11+ also works: `python3 <skill>/scripts/render.py …`.

  | Runner | Command | Notes |
  |---|---|---|
  | uv (preferred) | `uv run <script> <args>` | also enables the direct-call shebang below |
  | pipx | `pipx run <script> <args>` | |
  | hatch | `hatch run <script> <args>` | |
  | pdm | `pdm run <script> <args>` | |
  | python | `python3 <script> <args>` | fine here — no deps to resolve |

  If you want a runner and have none, uv is smallest (macOS/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`; Windows: `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`).

## Locating the script

This skill bundles its renderer at `scripts/render.py`, next to this `SKILL.md`. Invoke it by its full path — the directory this skill is installed in is its **skill directory**:

- In **Claude Code**: `~/.claude/skills/labelary-zpl/scripts/render.py`.
- On other agents, substitute that agent's skills path (e.g. `~/.cursor/skills/labelary-zpl/`, `.agents/skills/labelary-zpl/`).

Examples below write `<skill>/scripts/render.py` — replace `<skill>` with your actual skill directory. If `uv` is your runner, you can also call the script directly (its shebang invokes `uv run --script`):
```
<skill>/scripts/render.py <path/to/label.zpl>
```

## How to use

### 1. Render

PNG is the default (Labelary's native label preview, reads well as an image). Pick the line matching your runner:
```
uv run    <skill>/scripts/render.py <label.zpl> --width 4 --height 6
pipx run  <skill>/scripts/render.py <label.zpl> --width 4 --height 6
python3   <skill>/scripts/render.py <label.zpl> --width 4 --height 6
```

**Always set the label's physical size** with `--width`/`--height` (inches) and the printer density with `--dpmm` — these are not encoded in the ZPL, and a wrong size silently crops or shrinks the render. Defaults are `4x6` inches at `8` dpmm (203 dpi), the common shipping-label setup.

Density (`--dpmm`) must match the target printer: `6` (152 dpi), `8` (203 dpi), `12` (300 dpi), or `24` (600 dpi). At a given physical size, higher dpmm → more pixels.

For a multi-page PDF of **all** labels in the ZPL (vector, good for multi-label sheets):
```
uv run <skill>/scripts/render.py <label.zpl> --pdf --width 4 --height 6
```

If the ZPL defines multiple labels and you want PNG, render one at a time with `--index N` (0-based).

### 2. Parse the manifest

The script prints to stdout:
```
IMAGE: /Users/<you>/.claude-artifacts/labelary-zpl/label-ab12cd/label.png
FORMAT: png
LABELS: 1
SIZE: 812x406px
INDEX: 0
ROTATION: 0
WARNINGS: none
```
(`PDF:` instead of `IMAGE:` in `--pdf` mode; no `SIZE:`/`INDEX:` there.) Extract the path from the `IMAGE:`/`PDF:` line. `WARNINGS:` flags whether Labelary's linter found issues — if `yes`, re-run with `--dump-text` to read them. Errors go to stderr with a non-zero exit; do not retry blindly — read the error.

### 3. Inspect the render

Open the artifact at the path from step 2 with your file-reading tool.

- **If your tool supports multimodal image/PDF reading** (e.g. Claude Code's `Read`), look at the rendered label directly — the fastest, highest-fidelity check for placement, barcode presence, and clipping.
- **If your tool only reads text**, you can't see the image. Use `--dump-text` (step 4) to verify content and geometry from the ZPL field map.

### 4. Field map + linter (geometry / text-only fallback)

For positional questions ("is the barcode inside the label?", "did the address block shift?", "why is this field blank?"), or when your agent can't view images, re-run with `--dump-text`:
```
uv run <skill>/scripts/render.py <label.zpl> --width 4 --height 6 --dump-text
```
This adds an `ANALYSIS:` line pointing at `analysis.txt`, which contains:
- **Linter warnings** from Labelary (unsupported commands, suspect parameters).
- **A field map**: one line per positioned element as `[x,y] FD 'content'`, `[x,y] GB box(...)`, or `[x,y] <code> barcode <params>`. Coordinates are in **dots** (origin top-left); the header states the conversion (`1 mm = <dpmm> dots`, `1 inch = dpmm×25.4 dots`). Use these to reason about overlap and whether an element's origin falls within the label's dot dimensions (width_in × dpmm × 25.4).

### 5. Iterate

Edit the ZPL, re-run step 1, and **re-do step 3** to see the new render. Each distinct render (different ZPL or geometry) lands in its own content-hashed output dir, so prior renders aren't overwritten. Stop when the label matches what the user asked for.

## Flags reference

- `--dpmm {6,8,12,24}` — printer density in dots/mm. Default 8 (203 dpi).
- `--width N` / `--height N` — label size in inches. Default 4 × 6.
- `--index N` — which label to render (0-based) for multi-label ZPL. PNG only. Default 0.
- `--pdf` — render to a multi-page PDF of all labels instead of a single PNG.
- `--rotation {0,90,180,270}` — rotate the rendered label.
- `--out DIR` — override the output directory (default: a content-hashed dir under `~/.claude-artifacts`).
- `--dump-text` — also emit `analysis.txt` (field map + linter warnings).

## Diagnosing common Labelary errors

- **HTTP 400 / 404 with a body like `ERROR: …`** — the ZPL is malformed or produced no label for the requested index. The error body names the problem (e.g. "Requested 1st label but ZPL generated no labels" → check `^XA`/`^XZ` framing, or you asked for an `--index` that doesn't exist). Fix the ZPL and re-run.
- **HTTP 429** — rate-limited (the free API allows only a few requests/second). Wait a moment and retry; avoid rendering many labels in a tight loop.
- **Label looks cropped, tiny, or empty** — almost always a `--width`/`--height`/`--dpmm` mismatch, not a ZPL bug. Confirm the physical size and density match the intended printer before debugging the ZPL.
- **A command seems ignored** — Labelary's engine supports *most* ZPL formatting commands but not all. Unsupported ones (RFID `^Rx`/`^Wx`, network config `^N…`, and printer-hardware/serial commands) are silently skipped — they don't affect the printed layout, so this is usually harmless. If a *formatting* command isn't taking effect, check the `--dump-text` linter warnings and the command-support matrix at https://labelary.com/docs.html.

## Notes

- **Path examples use `~` and `<skill>`.** Most shell/exec tools expand `~`; if you splice the path into a tool argument that doesn't (a Python `subprocess` call, some agents' exec tools), substitute `$HOME` or the absolute path. Always replace `<skill>` with the real skill directory (see "Locating the script").
- **Output location:** by default, renders go to `~/.claude-artifacts/labelary-zpl/<basename>-<hash>/label.png` (or `label.pdf`) — a stable parent dir so a one-time read-permission grant for `~/.claude-artifacts/**` covers every render. Don't copy artifacts into the user's project unless asked; for a specific destination, pass `--out`.
- **Cleanup:** on every default-location render, the script prunes subdirs of `~/.claude-artifacts/labelary-zpl/` older than 30 days. `--out` paths are never touched. To wipe everything: `rm -rf ~/.claude-artifacts/labelary-zpl/`.
- **Font fidelity is approximate.** Labelary renders text with its own TrueType font set (converted from Zebra's proprietary formats), so exact glyph shapes and widths can differ slightly from a physical Zebra printer. Treat *element positions, sizing, and layout* as faithful, but fine typographic detail (and any custom/downloaded `~DU` font) as an approximation — verify critical fonts on real hardware.
- **Previewing colored stock / pre-printed logos:** Labelary supports two non-standard extensions a real printer ignores — `~BR` (background rectangle, RGB) and `~BI` (Base64 background image). Add them to the ZPL to preview a label against colored stock or a pre-printed logo; remove or leave them in (physical printers skip them). See https://labelary.com/docs.html.
- The script reads the ZPL as UTF-8 and sends it to Labelary over HTTPS. No data is stored beyond the rendered artifact.
