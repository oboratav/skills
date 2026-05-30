# Skills

A collection of [Agent Skills](https://github.com/vercel-labs/skills) that I've built for my own use.

| Skill | What it does | External service |
|---|---|---|
| [`docraptor-html-pdf`](skills/documents/docraptor-html-pdf/SKILL.md) | Render HTML files to PDF using PrinceXML for layout/print-CSS verification | [DocRaptor](https://docraptor.com) |
| [`labelary-zpl`](skills/zpl/labelary-zpl/SKILL.md) | Render ZPL II documents to PNG/PDF for layout & content verification | [Labelary](https://labelary.com) |

## Install

Install all:

```bash
npx skills add oboratav/skills
```

Install one:

```bash
npx skills add oboratav/skills --skill docraptor-html-pdf
```

Install for specific agents only:

```bash
npx skills add oboratav/skills --skill docraptor-html-pdf -a claude-code -a cursor
```

## Prerequisites

Each skill documents its own prerequisites in its `SKILL.md`.

- **`docraptor-html-pdf`** : A `$DOCRAPTOR_API_KEY` (free tier covers watermarked test renders) and a PEP 723 Python runner on `PATH` (e.g. `uv`, `pipx`, `hatch`, or `pdm`).
- **`labelary-zpl`** : No API key required (Labelary's public API is free). Python 3.11+ on `PATH` should be enough.

## License

[MIT](LICENSE) © 2026 Ömer Boratav
