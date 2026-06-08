# pdf-generator

OpenClaw shared PDF generation skill.

This skill keeps the formal report export path centralized:

```text
Markdown -> HTML -> optional PDF renderer
```

The main entry point is:

```bash
python3 scripts/md_to_pdf.py input.md output.pdf --renderer auto
```

When local PDF rendering is unstable, generate the stable HTML artifact only:

```bash
python3 scripts/md_to_pdf.py input.md output.pdf --renderer none
```

See `SKILL.md` for OpenClaw usage rules and report-format constraints.
