---
name: docraptor-html-pdf
description: Render an HTML file to PDF via DocRaptor (which uses PrinceXML) so the agent can visually verify layout, page breaks, headers/footers, and print-specific CSS. Use whenever asked to review, debug, or iterate on a print-ready HTML template (invoices, letterheads, contracts, cards) — anything where layout matters.
license: MIT
allowed-tools: Read, Bash
metadata:
  author: Ömer Boratav
  homepage: https://github.com/oboratav/skills
---

# docraptor-html-pdf

Renders an HTML file to PDF via DocRaptor (PrinceXML) and writes it to a temp dir so you can inspect it. The resulting PDF is your verification artifact: open it with your file-reading tool and check the layout against what the user asked for.

> **Best results on agents with multimodal PDF reading.** This skill is at its strongest when your agent can read a PDF *visually* (e.g. Claude Code's `Read` tool ingests PDFs as rendered pages plus extracted text). On agents without visual PDF support, you can still verify text content and geometry — use the `--dump-text` mode (step 4) as your fallback.

## Prerequisites

1. **`$DOCRAPTOR_API_KEY` must be set in the environment.** Check this *first*, before writing or rendering any HTML — if it isn't set, stop and ask the user to export it (get one from https://docraptor.com). Do not invent or guess a key, and don't do speculative work on a doomed run.

2. **A PEP 723–compliant script runner must be on `PATH`.** Probe with `command -v uv pipx hatch pdm` and use the first match. All of them resolve the script's inline dependencies (`docraptor`, `pymupdf`) into a cached, isolated env automatically.

   | Runner | Command | Min version | Isolated env? |
   |---|---|---|---|
   | uv (preferred) | `uv run <script> <args>` | 0.1+ | yes |
   | pipx | `pipx run <script> <args>` | 1.4.2+ | yes |
   | hatch | `hatch run <script> <args>` | 1.10+ | yes |
   | pdm | `pdm run <script> <args>` | 2.16+ | yes |
   | pip (last resort, two-step) | `pip install --requirements-from-script <script>` then `python <script> <args>` | pip 26+ | **no** — installs into the active Python env |

   If none are installed, ask the user to install one. uv is smallest and most adopted — on macOS/Linux:
   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
   (Windows: `powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`.)

## Locating the script

This skill bundles its renderer at `scripts/render.py`, right next to this `SKILL.md`. Invoke it by its full path — the directory this skill is installed in is its **skill directory**:

- In **Claude Code** that's `~/.claude/skills/docraptor-html-pdf/`, so the script is `~/.claude/skills/docraptor-html-pdf/scripts/render.py`.
- On other agents, substitute that agent's skills path (e.g. `~/.cursor/skills/docraptor-html-pdf/`, `.agents/skills/docraptor-html-pdf/`, etc.).

The examples below write `<skill>/scripts/render.py` — replace `<skill>` with your actual skill directory.

## How to use

Use whichever runner the prereq probe matched first — each one's literal command is shown below.

If `uv` is the matched runner, you can also call the script directly (the shebang `#!/usr/bin/env -S uv run --script` invokes `uv run --script` for you):
```
<skill>/scripts/render.py <path/to/file.html> --test
```

### 1. Render

For iteration (free, but watermarked; ignore the watermark when checking the PDF). Pick the line matching your runner:
```
uv run    <skill>/scripts/render.py <path/to/file.html> --test
pipx run  <skill>/scripts/render.py <path/to/file.html> --test
hatch run <skill>/scripts/render.py <path/to/file.html> --test
pdm run   <skill>/scripts/render.py <path/to/file.html> --test
```

For final QA (clean, costs DocRaptor credits — only when the user wants the real output), drop `--test` from any of the lines above:
```
uv run <skill>/scripts/render.py <path/to/file.html>
```

**Default to `--test` while you're iterating.** Production mode burns billable credits on every run; only drop the flag when the user explicitly wants a final, watermark-free PDF.

At the end of the watermarked iteration process, suggest a final QA round using DocRaptor credits — this is often helpful because the watermarks can obscure portions of the output.

If the HTML references images/stylesheets/fonts via **relative URLs**, also pass `--referrer <base-url>` so DocRaptor resolves them against that base. Without it, relative URLs fail silently and assets render missing — if you see a render where images or fonts are absent, suspect this first.

### 2. Parse the manifest

The script prints to stdout:
```
PDF: /Users/<you>/.claude-artifacts/docraptor-html-pdf/letterhead-ab12cd/document.pdf
PAGES: 3
MODE: test
```

Extract the path from the `PDF:` line. Errors go to stderr with a non-zero exit; do not retry blindly — read the error.

### 3. Inspect the PDF

Open the PDF at the path from step 2 with your file-reading tool.

- **If your tool supports visual/multimodal PDF rendering** (e.g. Claude Code's `Read`), inspect the rendered pages directly — that's the highest-fidelity check for layout, page breaks, and print CSS. Claude Code's `Read` returns each page both visually and as extracted text; for PDFs over 10 pages pass the `pages` parameter (e.g. `pages: "1-5"`), and note that Read accepts at most 20 pages per call, so for longer PDFs call it multiple times with ranges like `"1-20"`, `"21-40"`.
- **If your tool only reads text**, you cannot see the visual layout. Fall back to `--dump-text` (step 4) to verify text content and element geometry.

### 4. Geometry checks (and text-only fallback)

For positional questions ("is the logo's bbox in the top-right of page 1?", "did the address block move?"), or when your agent can't render the PDF visually, re-run with `--dump-text`:
```
uv run <skill>/scripts/render.py <html> --test --dump-text
```
This adds `TEXT:` lines to the manifest pointing at `page-NN.txt` files. Each line in those files is `[x0,y0,x1,y1] 'text content'` — PyMuPDF block coordinates: origin top-left of the page, units in points (1/72 inch). This is PyMuPDF's normalized convention, not raw PDF user space (which has a bottom-left origin) — trust the numbers as printed.

### 5. Iterate

Edit the HTML, re-run step 1, and **re-do step 3** to see the new render. Each edit produces a fresh output directory (keyed by content hash), so old renders don't get overwritten. Stop when the layout matches what the user asked for.

## Flags reference

- `--test` — DocRaptor test mode (free, watermarked, not metered against credits).
- `--referrer URL` — base URL for resolving relative paths in the HTML.
- `--out DIR` — override the output directory (default: a content-hashed dir under the system temp).
- `--dump-text` — also emit per-page text + bounding boxes via pymupdf.

## Diagnosing common DocRaptor errors

- **HTTP 401 / 403** — API key is wrong or expired. Tell the user; do not retry.
- **HTTP 422** — Prince couldn't render the HTML. The error body usually pinpoints the offending line/CSS rule. Fix the HTML and re-run.
- **HTTP 429** — Rate-limited. Wait and try again, or batch fewer renders.
- **Render succeeds but images/fonts are missing** — likely a missing `--referrer`, or the referenced URL is unreachable. Confirm the asset URLs in the HTML.

## Notes

- **Path examples use `~` and `<skill>`.** Most shell/exec tools expand `~`; if you splice the script path into a tool argument that doesn't (a Python `subprocess` call, some agents' exec tools), substitute `$HOME` or the absolute path. Always replace `<skill>` with the real skill directory (see "Locating the script").
- **Output location:** by default, renders go to `~/.claude-artifacts/docraptor-html-pdf/<basename>-<hash>/document.pdf` — a stable parent dir so a one-time read-permission grant for `~/.claude-artifacts/**` covers every render in every project. Don't copy artifacts into the user's project unless explicitly asked; if they want a specific destination, pass `--out`.
- **Cleanup:** on every default-location render, the script prunes subdirs of `~/.claude-artifacts/docraptor-html-pdf/` whose mtime is older than 30 days. Renders made within `--out` paths are never touched — those are user-chosen destinations. To wipe everything immediately: `rm -rf ~/.claude-artifacts/docraptor-html-pdf/`.
- `prince_options` are hard-coded to `{"javascript": True, "no_subset_fonts": True}`. If a template needs different Prince options, edit the script.
- The script reads HTML as UTF-8.
