---
name: pdf-generator
description: Generate PDF documents from various sources (Markdown, HTML, images). Use when the user needs to create PDF files, convert documents to PDF format, or generate reports in PDF. Supports Markdown-to-PDF, HTML-to-PDF, and image-to-PDF conversion with customizable styling.
---

# PDF Generator Skill

Generate PDF documents from Markdown, HTML, or images. This exporter is the shared, preferred path for formal user-facing PDFs in OpenClaw.

## Capabilities

- Convert Markdown to PDF with styling
- Convert HTML to PDF
- Merge multiple files into PDF
- Add headers, footers, and page numbers

## Usage

### Markdown to PDF

Use the provided script:

```bash
python3 scripts/md_to_pdf.py input.md output.pdf [--css style.css]
```

### HTML to PDF

```bash
python3 scripts/html_to_pdf.py input.html output.pdf
```

### Python API

```python
from scripts.md_to_pdf import markdown_to_pdf

markdown_to_pdf("input.md", "output.pdf", title="My Report")
```

## Dependencies

- The bundled `scripts/md_to_pdf.py` is the single shared exporter
- It now always renders a stable HTML artifact first
- PDF rendering is a second step and may use:
  - `chromium`
  - `soffice`
  - `none` (HTML-only fallback)
- The shared exporter applies the standardized business-style Chinese layout and centered page numbers when a PDF renderer succeeds

## Notes

- Prefer the bundled `scripts/md_to_pdf.py` for formal Chinese reports
- Use the shared exporter as the single source of truth for table width, appendix layout, paragraph blocks, and page numbering
- Do not replace this exporter with ad hoc in-session PDF scripts for production deliverables
- If local PDF rendering is unstable on the current machine, do not invent a parallel chain; keep using the shared exporter and fall back to HTML-only mode

## Standard Format (Final Shared Chain)

> **重要**：所有正式 PDF（包括政策规划建议书、尽调报告、客户研究报告）统一走当前共享链：
> `Markdown -> HTML -> optional PDF renderer`
> 唯一正式入口：`~/.openclaw/workspace/skills/pdf-generator/scripts/md_to_pdf.py`

### 固定版式规则
- 政策规划建议书与正式报告统一使用共享商务版式
- `###` 级标题（如 `2.2 ...`）与表格左边界对齐
- `####` 级标题（如 `通用政策` / `专项政策`）与对应表格左边界对齐
- 表头标题行文字上下居中
- 表格正文默认采用更紧凑的单元格留白与行高
- 长表必须在 HTML 生成阶段主动切块，并重复表头，避免单元格跨页被拦腰切开
- 页码统一由共享链追加，不允许各 agent 自己实现一套页码逻辑

### 使用要求
- 所有 agent 生成正式 PDF 时，只能调用 `scripts/md_to_pdf.py`
- 不再使用历史 `md_to_pdf_standard.py`、ReportLab 脚本、临时 `generate_report.py`、ad hoc `.docx -> .pdf` 路径
- 如果共享链格式有问题，只修共享链，不允许为单个 agent 复制一条新导出链

### 调用方式
```bash
python3 ~/.openclaw/workspace/skills/pdf-generator/scripts/md_to_pdf.py input.md output.pdf
```

### 当前推荐调用

本机 PDF 渲染稳定时：
```bash
python3 ~/.openclaw/workspace/skills/pdf-generator/scripts/md_to_pdf.py input.md output.pdf --renderer auto
```

本机 PDF 渲染不稳定时：
```bash
python3 ~/.openclaw/workspace/skills/pdf-generator/scripts/md_to_pdf.py input.md output.pdf --renderer none
```

这会稳定保留 `output.html`，供稳定环境后续打印 PDF。

调用前 markdown 仍需完成必要的 emoji 替换（如 `💰 -> [商机]`、`⚠️ -> [注]`）和乱引号清理。
