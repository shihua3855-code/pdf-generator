#!/usr/bin/env python3
"""
Convert Markdown to a stable HTML artifact and optionally render PDF.

Preferred workflow:
  1. Markdown -> HTML (always)
  2. HTML -> PDF (optional renderer step)

Why:
  - Formal content and layout should still be recoverable even when the local
    PDF renderer is unstable on a specific machine.
  - PDF rendering can then be retried in a more reliable environment without
    regenerating the report body.
"""
import argparse
import html
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def _escape_inline(text: str) -> str:
    # Strip policy IDs before escaping
    text = re.sub(r'YZ-(?:GEN|FIN|AUTO|TALENT)-\d{3}(?:-\d{3})?', '', text)
    text = re.sub(r'方向\d+', '', text)
    text = html.escape(text)
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'\*(.+?)\*', r'<em>\1</em>', text)
    text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2">\1</a>', text)
    return text


def _convert_markdown_to_html(md_content: str, title=None, table_mode: str = 'smart') -> str:
    if '===DELIVERY_SUMMARY===' in md_content:
        md_content = md_content.split('===DELIVERY_SUMMARY===', 1)[0].rstrip() + '\n'
    lines = md_content.splitlines()
    out = []
    i = 0
    in_ul = False
    in_ol = False
    in_code = False
    code_lines: list[str] = []
    seen_h1 = False
    meta_consumed = False

    def close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append('</ul>')
            in_ul = False
        if in_ol:
            out.append('</ol>')
            in_ol = False

    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip('\n')
        stripped = line.strip()

        if stripped.startswith('```'):
            close_lists()
            if in_code:
                body = '\n'.join(html.escape(x) for x in code_lines)
                out.append(f'<pre class="codeblock">{body}</pre>')
                code_lines = []
                in_code = False
            else:
                in_code = True
            i += 1
            continue

        if in_code:
            code_lines.append(line)
            i += 1
            continue

        if stripped.startswith('<div') and 'page-break' in stripped and stripped.endswith('</div>'):
            close_lists()
            out.append(stripped)
            i += 1
            continue

        if not stripped:
            close_lists()
            i += 1
            continue

        if re.match(r'^\|.*\|$', stripped):
            close_lists()
            table_lines = []
            while i < len(lines) and re.match(r'^\|.*\|$', lines[i].strip()):
                table_lines.append(lines[i].strip())
                i += 1
            rows = []
            for tl in table_lines:
                if re.match(r'^\|?[\-: ]+\|[\-:| ]*$', tl):
                    continue
                cells = [c.strip() for c in tl.strip('|').split('|')]
                rows.append(cells)
            if rows:
                header = [c.strip() for c in rows[0]]
                table_class = 'report-table'
                if header[:2] == ['项目', '信息']:
                    table_class += ' profile-table'
                elif header[:4] == ['编号', '来源', '内容', '可信度']:
                    table_class += ' ledger-table'
                elif any(h in ('证据强度', '支持度', '验证状态') for h in header):
                    table_class += ' evidence-table'

                def _table_style() -> str:
                    return 'width:100%;min-width:100%;max-width:100%;border-collapse:separate;border-spacing:0;margin:0;font-size:9.0pt;table-layout:fixed;'

                def _widths() -> list[str]:
                    col_count = len(header)
                    if 'profile-table' in table_class:
                        return ['22%', '78%']
                    if 'ledger-table' in table_class:
                        return ['8%', '18%', '56%', '18%']
                    if 'evidence-table' in table_class:
                        if col_count == 4:
                            return ['12%', '46%', '24%', '18%']
                        if col_count == 3:
                            return ['18%', '60%', '22%']
                    if col_count == 2:
                        return ['22%', '78%']
                    if col_count == 3:
                        return ['18%', '60%', '22%']
                    if col_count == 4:
                        if header and header[0] in ('序号', '编号'):
                            return ['8%', '18%', '56%', '18%']
                        return ['16%', '18%', '42%', '24%']
                    if col_count == 5:
                        if header and header[0] in ('序号', '编号'):
                            return ['7%', '18%', '32%', '28%', '15%']
                        return ['14%', '16%', '26%', '24%', '20%']
                    return [f"{round(100/col_count, 2)}%" for _ in range(col_count)]

                widths = _widths()

                def _cell_style(col_idx: int, is_header: bool, row_idx: int) -> str:
                    parts = [
                        'vertical-align:middle',
                        'word-break:normal'
                    ]
                    if col_idx < len(widths):
                        parts.append(f'width:{widths[col_idx]}')
                    if is_header:
                        parts += [
                            'background:#dfe9f1',
                            'font-weight:700',
                            'color:#16324a',
                            'text-align:center',
                            'padding:13px 10px 5px 10px',
                            'line-height:1.28',
                            'min-height:26pt',
                            "font-family:'PingFang SC','Microsoft YaHei','Noto Sans CJK SC',sans-serif"
                        ]
                    else:
                        parts.append('padding:2px 8px 2px 8px'); parts.append('line-height:1.08'); parts.append('font-size:8.6pt')
                        parts.append('background:#ffffff' if row_idx % 2 == 1 else 'background:#f7f9fb')
                        if col_idx == 0:
                            parts += ['text-align:center', 'color:#274c68', 'font-weight:700', "font-family:'PingFang SC','Microsoft YaHei','Noto Sans CJK SC',sans-serif'"]
                        else:
                            parts += ['text-align:center', "font-family:'PingFang SC','Microsoft YaHei','Noto Sans CJK SC',sans-serif'"]
                    if 'profile-table' in table_class and col_idx == 0 and not is_header:
                        parts.append('background:#eef3f7')
                    return ';'.join(parts)

                def _with_extra(style: str, extra: str | None = None) -> str:
                    if not extra:
                        return style
                    if style.endswith(';'):
                        return style + extra
                    return style + ';' + extra

                def _pct_num(width: str) -> float:
                    try:
                        return float(width.replace('%', '').strip())
                    except Exception:
                        return 100.0 / max(1, len(widths))

                def _estimate_lines(cell_text: str, width: str) -> int:
                    text_val = re.sub(r'\s+', '', cell_text or '')
                    if not text_val:
                        return 1
                    width_pct = _pct_num(width)
                    chars_per_line = max(4, int(width_pct * 0.42))
                    return max(1, math.ceil(len(text_val) / chars_per_line))

                def _row_units(row: list[str]) -> int:
                    line_estimates = []
                    for idx, cell in enumerate(row):
                        w = widths[idx] if idx < len(widths) else widths[-1]
                        line_estimates.append(_estimate_lines(cell, w))
                    return max(1, max(line_estimates))

                def _chunk_rows(body_rows: list[list[str]]) -> list[list[list[str]]]:
                    col_count = len(header)
                    if col_count >= 7:
                        first_limit, next_limit = 34, 42
                    elif col_count >= 5:
                        first_limit, next_limit = 60, 84
                    else:
                        first_limit, next_limit = 42, 56

                    chunks: list[list[list[str]]] = []
                    chunk_units: list[int] = []
                    current: list[list[str]] = []
                    current_units = 0
                    current_limit = first_limit

                    for row in body_rows:
                        units = _row_units(row)
                        effective_units = max(2, units)
                        if current and (current_units + effective_units > current_limit):
                            chunks.append(current)
                            chunk_units.append(current_units)
                            current = []
                            current_units = 0
                            current_limit = next_limit
                        current.append(row)
                        current_units += effective_units
                    if current:
                        chunks.append(current)
                        chunk_units.append(current_units)

                    # Avoid a tiny final continuation chunk when it can still fit naturally
                    # into the previous page-sized continuation block.
                    while len(chunks) >= 2 and len(chunks[-1]) <= 3:
                        tail = chunks[-1]
                        tail_units = chunk_units[-1]
                        prev_units = chunk_units[-2]
                        if prev_units + tail_units <= next_limit + 4:
                            chunks[-2].extend(tail)
                            chunk_units[-2] = prev_units + tail_units
                            chunks.pop()
                            chunk_units.pop()
                        else:
                            break

                    return chunks or [body_rows]

                body_rows = rows[1:]
                if table_mode in ('chunked', 'smart'):
                    row_chunks = _chunk_rows(body_rows) if body_rows else [[]]
                    total_units = sum(_row_units(r) for r in body_rows) if body_rows else 0
                    row_count = len(body_rows)
                    # In smart mode, only promote to chunked continuation tables when the
                    # table is truly long enough to need pagination help. Small and medium
                    # tables should stay as one table so headers do not reappear mid-page.
                    smart_should_chunk = (
                        row_count >= 18
                        or total_units >= 56
                    )
                    use_chunked = table_mode == 'chunked' or (table_mode == 'smart' and smart_should_chunk and len(row_chunks) > 1)

                    if use_chunked:
                        for chunk_idx, chunk in enumerate(row_chunks):
                            table_margin = '12px auto 18px auto' if chunk_idx == 0 else '10px auto 10px auto'
                            continuation_class = '' if chunk_idx == 0 else ' continued-table'
                            if chunk_idx > 0:
                                out.append('<div class="page-break"></div>')
                            wrapper_style = f'display:block;width:100%;margin:{table_margin};box-sizing:border-box;page-break-inside:avoid;break-inside:avoid;'
                            out.append(f'<div class="table-chunk-wrap{continuation_class}" style="{wrapper_style}">')
                            if chunk_idx == 0:
                                out.append(f'<table class="{table_class} chunked-table{continuation_class}" width="100%" align="center" style="{_table_style()}">')
                                out.append('<colgroup>' + ''.join(f'<col width="{w}" style="width:{w};" />' for w in widths) + '</colgroup>')
                                out.append('<thead><tr>' + ''.join(
                                    f'<th style="{_cell_style(i, True, 0)}">{_escape_inline(c)}</th>' for i, c in enumerate(header)
                                ) + '</tr></thead>')
                                out.append('<tbody>')
                                if chunk:
                                    base_idx = sum(len(c) for c in row_chunks[:chunk_idx])
                                    for offset, row in enumerate(chunk, start=1):
                                        r_idx = base_idx + offset
                                        out.append('<tr>' + ''.join(
                                            f'<td style="{_cell_style(c_idx, False, r_idx)}">{_escape_inline(c)}</td>' for c_idx, c in enumerate(row)
                                        ) + '</tr>')
                                    out.append('</tbody>')
                                out.append('</table>')
                            else:
                                out.append(f'<table class="{table_class} continued-header-table" width="100%" align="center" style="{_table_style()}">')
                                out.append('<colgroup>' + ''.join(f'<col width="{w}" style="width:{w};" />' for w in widths) + '</colgroup>')
                                out.append('<tbody><tr>' + ''.join(
                                    f'<th style="{_cell_style(i, True, 0)}">{_escape_inline(c)}</th>' for i, c in enumerate(header)
                                ) + '</tr></tbody></table>')
                                out.append(f'<table class="{table_class} continued-body-table" width="100%" align="center" style="{_table_style()}">')
                                out.append('<colgroup>' + ''.join(f'<col width="{w}" style="width:{w};" />' for w in widths) + '</colgroup>')
                                out.append('<tbody>')
                                if chunk:
                                    base_idx = sum(len(c) for c in row_chunks[:chunk_idx])
                                    for offset, row in enumerate(chunk, start=1):
                                        r_idx = base_idx + offset
                                        out.append('<tr>' + ''.join(
                                            f'<td style="{_cell_style(c_idx, False, r_idx)}">{_escape_inline(c)}</td>' for c_idx, c in enumerate(row)
                                        ) + '</tr>')
                                    out.append('</tbody>')
                                out.append('</table>')
                            out.append('</div>')
                    else:
                        out.append('<div class="table-wrap" style="display:block;width:100%;margin:12px auto 18px auto;box-sizing:border-box;page-break-inside:avoid;break-inside:avoid;">')
                        out.append(f'<table class="{table_class}" width="100%" align="center" style="{_table_style()}">')
                        out.append('<colgroup>' + ''.join(f'<col width="{w}" style="width:{w};" />' for w in widths) + '</colgroup>')
                        out.append('<thead><tr>' + ''.join(
                            f'<th style="{_cell_style(i, True, 0)}">{_escape_inline(c)}</th>' for i, c in enumerate(header)
                        ) + '</tr></thead>')
                        out.append('<tbody>')
                        for r_idx, row in enumerate(body_rows, start=1):
                            out.append('<tr>' + ''.join(
                                f'<td style="{_cell_style(c_idx, False, r_idx)}">{_escape_inline(c)}</td>' for c_idx, c in enumerate(row)
                            ) + '</tr>')
                        out.append('</tbody></table>')
                        out.append('</div>')
                else:
                    out.append('<div class="table-wrap" style="display:block;width:100%;margin:12px auto 18px auto;box-sizing:border-box;page-break-inside:avoid;break-inside:avoid;">')
                    out.append(f'<table class="{table_class}" width="100%" align="center" style="{_table_style()}">')
                    out.append('<colgroup>' + ''.join(f'<col width="{w}" style="width:{w};" />' for w in widths) + '</colgroup>')
                    out.append('<thead><tr>' + ''.join(
                        f'<th style="{_cell_style(i, True, 0)}">{_escape_inline(c)}</th>' for i, c in enumerate(header)
                    ) + '</tr></thead>')
                    out.append('<tbody>')
                    for r_idx, row in enumerate(body_rows, start=1):
                        out.append('<tr>' + ''.join(
                            f'<td style="{_cell_style(c_idx, False, r_idx)}">{_escape_inline(c)}</td>' for c_idx, c in enumerate(row)
                        ) + '</tr>')
                    out.append('</tbody></table>')
                    out.append('</div>')
            continue

        if stripped in ('---', '***', '___'):
            close_lists()
            out.append('<hr />')
            i += 1
            continue

        m = re.match(r'^(#{1,6})\s+(.*)$', stripped)
        if m:
            close_lists()
            level = len(m.group(1))
            heading_text = _escape_inline(m.group(2))
            if level == 3:
                out.append('<p class="section-h3" style="width:98%;margin:24px auto 4px auto;padding:0;text-indent:0;font-size:12.5pt;line-height:1.35;font-weight:700;color:#16324a;page-break-after:avoid;break-after:avoid;"><strong>' + heading_text + '</strong></p>')
            elif level == 4:
                out.append('<p class="section-h4" style="width:auto;margin:14px 1% 6px 1%;padding:0;text-indent:0;font-size:11pt;line-height:1.35;font-weight:700;color:#16324a;page-break-after:avoid;break-after:avoid;"><strong>　' + heading_text + '</strong></p>')
            else:
                out.append(f'<h{level}>{heading_text}</h{level}>')
            if level == 1:
                seen_h1 = True
            i += 1
            continue

        if stripped.startswith('> '):
            close_lists()
            out.append(f'<blockquote>{_escape_inline(stripped[2:])}</blockquote>')
            i += 1
            continue

        normalized_bullet = re.sub(r'^[•●▪◦]\s*[-–—]?\s*', '- ', stripped)
        if re.match(r'^[-*]\s+', normalized_bullet):
            if in_ol:
                out.append('</ol>')
                in_ol = False
            if not in_ul:
                out.append('<ul>')
                in_ul = True
            item = re.sub(r'^[-*]\s+', '', normalized_bullet)
            out.append(f'<li>{_escape_inline(item)}</li>')
            i += 1
            continue

        if re.match(r'^\d+\.\s+', stripped):
            if in_ul:
                out.append('</ul>')
                in_ul = False
            if not in_ol:
                out.append('<ol>')
                in_ol = True
            ordered_item = re.sub(r'^\d+\.\s+', '', stripped)
            out.append(f'<li>{_escape_inline(ordered_item)}</li>')
            i += 1
            continue

        close_lists()
        para = [stripped]
        j = i + 1
        while j < len(lines):
            nxt = lines[j].strip()
            if not nxt:
                break
            if nxt.startswith('```'):
                break
            if re.match(r'^(#{1,6})\s+', nxt) or nxt.startswith('> ') or nxt in ('---', '***', '___'):
                break
            if re.match(r'^\|.*\|$', nxt) or re.match(r'^[-*]\s+', nxt) or re.match(r'^\d+\.\s+', nxt):
                break
            if re.match(r'^[•●▪◦]\s*[-–—]?\s*', nxt):
                break
            para.append(nxt)
            j += 1
        para_text = " ".join(para)
        if seen_h1 and not meta_consumed and any(k in para_text for k in ('报告日期', '研究员', '报告性质', '主体确认')):
            meta_text = para_text.replace('研究员： Amanda', '').replace('研究员：Amanda', '').replace('  ', ' ').strip()
            out.append(f'<p class="report-meta">{_escape_inline(meta_text)}</p>')
            meta_consumed = True
        else:
            if re.fullmatch(r'\*\*.+?\*\*', para_text):
                lead_text = para_text[2:-2].strip()
                out.append(f'<p class="lead-note" style="margin:10px 0 10px 0;line-height:1.45;font-weight:700;color:#16324a;text-indent:0;">{_escape_inline(lead_text)}</p>')
            elif re.match(r'^\*\*[^*]+\*\*(?:[：:（(].*)?$', para_text):
                out.append(f'<p class="lead-note" style="margin:10px 0 10px 0;line-height:1.45;color:#16324a;text-indent:0;">{_escape_inline(para_text)}</p>')
            elif para_text.startswith('**备注：**') or para_text.startswith('**建议：**'):
                out.append(f'<p class="lead-note" style="margin:10px 0 10px 0;line-height:1.5;color:#16324a;text-indent:0;">{_escape_inline(para_text)}</p>')
            else:
                out.append(f'<p class="body-paragraph" style="margin:24px 0 16px 0;line-height:1.68;text-indent:0;white-space:normal;">{_escape_inline(para_text)}</p>')
        i = j

    close_lists()
    if in_code and code_lines:
        body = '\n'.join(html.escape(x) for x in code_lines)
        out.append(f'<pre class="codeblock">{body}</pre>')

    css = f"""
    <meta charset="UTF-8">
    <title>{html.escape(title or 'Document')}</title>
    <style>
    :root {{
      --navy: #16324a;
      --navy-2: #274c68;
      --slate: #5f6f7d;
      --line: #c6d3df;
      --line-strong: #a7bac8;
      --line-accent: #97adbc;
      --fill: #eef3f7;
      --fill-2: #f7f9fb;
      --text: #1f2933;
      --muted: #6b7785;
    }}
    @page {{ size: A4; margin: 18mm 15mm 18mm 15mm; @bottom-center {{ content: counter(page); font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif; font-size: 9pt; color: #6b7785; }} }}
    body {{ font-family: 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; font-size: 10.8pt; line-height: 1.68; color: var(--text); margin: 0; text-align: left; }}
    h1 {{ font-size: 22pt; font-weight: 700; letter-spacing: 0.2px; color: var(--navy); margin: 0 0 10px; padding-bottom: 10px; border-bottom: 2px solid var(--navy); }}
    h2 {{ font-size: 15.5pt; font-weight: 700; color: var(--navy); margin: 26px 0 12px; padding-bottom: 6px; border-bottom: 1px solid var(--line); }}
    h3, h4 {{ margin: 0; }}
    p {{ margin: 7px 0; text-indent: 2em; }}
    p.report-meta, li p, td p, th p {{ text-indent: 0; margin: 0; }}
    p.report-meta {{ font-size: 9.3pt; color: var(--muted); line-height: 1.55; margin: 0 0 18px; }}
    p.body-paragraph {{ margin: 24px 0 16px 0; line-height: 1.8; font-family: 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; font-size: 10.5pt; font-weight: 400; }}
    p.lead-note {{ text-indent: 0; margin: 20px 0 12px 0; }}
    ul, ol {{ margin: 8px 0 10px 20px; padding: 0; }}
    li {{ margin: 4px 0; }}
    table.report-table {{ border-collapse: separate; border-spacing: 0; width: calc(100% - 2.4px) !important; min-width: calc(100% - 2.4px) !important; max-width: calc(100% - 2.4px) !important; margin: 0 auto !important; font-size: 8.6pt; table-layout: fixed; page-break-inside: auto; break-inside: auto; background: #ffffff; }}
    table.report-table thead {{ display: table-header-group; }}
    table.report-table tfoot {{ display: table-footer-group; }}
    tr {{ page-break-inside: avoid; break-inside: avoid; }}
    table.report-table th, table.report-table td {{ border: none; vertical-align: middle; word-break: break-word; overflow-wrap: anywhere; page-break-inside: avoid; break-inside: avoid; box-sizing: border-box; }}
    table.report-table tr > *:first-child {{ border-left: 1.2px solid #7f97a8; }}
    table.report-table tr > * + * {{ border-left: 0.7px solid var(--line-strong); }}
    table.report-table tr > *:last-child {{ border-right: 1.2px solid #7f97a8; }}
    table.report-table thead tr:first-child > * {{ border-top: 1.2px solid #7f97a8; border-bottom: 0.7px solid var(--line-strong); }}
    table.report-table tbody tr + tr > * {{ border-top: 0.7px solid var(--line-strong); }}
    table.report-table tbody tr:last-child > * {{ border-bottom: 1.2px solid #7f97a8; }}
    table.report-table.continued-table tr:first-child > * {{ border-top: 1.2px solid #7f97a8; border-bottom: 0.7px solid var(--line-strong); }}
    table.continued-header-table tbody tr:last-child > * {{ border-bottom: 0 !important; }}
    table.continued-body-table tbody tr:first-child > * {{ border-top: 0 !important; }}
    table.report-table th {{ background: #eaf0f5; font-weight: 700; color: var(--navy); padding: 13px 10px 5px 10px !important; line-height: 1.28 !important; min-height: 26pt; }}
    table.report-table td {{ padding: 2px 8px 2px 8px !important; line-height: 1.08 !important; font-size: 8.6pt; }}
    table.report-table tbody tr:nth-child(even) td {{ background: var(--fill-2); }}
    table.profile-table th:nth-child(1), table.profile-table td:nth-child(1) {{ width: 22%; font-weight: 600; color: var(--navy-2); }}
    table.profile-table th:nth-child(2), table.profile-table td:nth-child(2) {{ width: 78%; }}
    table.ledger-table th:nth-child(1), table.ledger-table td:nth-child(1) {{ width: 9%; }}
    table.ledger-table th:nth-child(2), table.ledger-table td:nth-child(2) {{ width: 18%; }}
    table.ledger-table th:nth-child(3), table.ledger-table td:nth-child(3) {{ width: 56%; }}
    table.ledger-table th:nth-child(4), table.ledger-table td:nth-child(4) {{ width: 18%; }}
    blockquote {{ border-left: 3px solid var(--navy-2); margin: 8px 0 3px 0; padding: 10px 16px; background: var(--fill); color: var(--text); font-weight: 400; font-family: 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; font-size: 10.5pt; line-height: 1.8; }}
    blockquote strong {{ color: var(--navy); font-weight: 700; font-family: 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; font-size: 10.5pt; }}
    code {{ font-family: 'SF Mono', Menlo, Monaco, monospace; background: #f3f5f7; padding: 1px 4px; border-radius: 3px; }}
    pre.codeblock {{ white-space: pre-wrap; word-break: break-word; background: #f7f9fb; border: 1px solid var(--line); border-left: 3px solid var(--navy-2); padding: 10px 12px; margin: 10px 0 16px; font-family: 'SF Mono', Menlo, Monaco, monospace; font-size: 9.2pt; line-height: 1.55; }}
    hr {{ border: none; border-top: 1px solid var(--line-strong); margin: 18px 0; }}
    strong {{ color: var(--navy); font-weight: 700; font-family: 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; }}
    table.report-table th, table.report-table td {{ font-family: 'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif; font-weight: 400; }}
    .page-break {{ page-break-before: always; break-before: page; height: 0; margin: 0; padding: 0; }}
    a {{ color: var(--navy-2); text-decoration: none; }}
    </style>
    """
    return f'<!DOCTYPE html><html><head>{css}</head><body>' + '\n'.join(out) + '</body></html>'


def markdown_to_html(input_file, output_file, title=None, table_mode: str = 'smart'):
    """Write a stable HTML artifact for later PDF rendering."""
    try:
        md_path = Path(input_file)
        out_path = Path(output_file)
        html_content = _convert_markdown_to_html(md_path.read_text(encoding='utf-8'), title=title, table_mode=table_mode)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(html_content, encoding='utf-8')
        print(f'HTML generated: {out_path}')
        return True
    except Exception as e:
        print(f'Error generating HTML: {e}')
        return False


def _find_soffice():
    for candidate in ('soffice', '/opt/homebrew/bin/soffice', '/Applications/LibreOffice.app/Contents/MacOS/soffice'):
        path = shutil.which(candidate) or (candidate if os.path.exists(candidate) else None)
        if path:
            return path
    return None


def _find_chromium():
    candidates = [
        '/Users/caojie/Library/Caches/ms-playwright/chromium_headless_shell-1224/chrome-headless-shell-mac-arm64/chrome-headless-shell',
        '/Users/caojie/Library/Caches/ms-playwright/chromium-1224/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing',
        shutil.which('google-chrome'),
        shutil.which('chromium'),
        shutil.which('chromium-browser'),
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def _add_page_numbers(pdf_path: Path) -> None:
    """Add centered page numbers using the stable system Python PDF stack when available."""
    system_python = Path('/usr/bin/python3')
    if not system_python.exists():
        return

    helper_code = r"""
from pathlib import Path
from io import BytesIO

try:
    from PyPDF2 import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
except Exception:
    raise SystemExit(0)

pdf_path = Path(__import__('sys').argv[1])
reader = PdfReader(str(pdf_path))
writer = PdfWriter()
W, H = A4
for i, page in enumerate(reader.pages, start=1):
    packet = BytesIO()
    c = canvas.Canvas(packet, pagesize=A4)
    c.setFont('Helvetica', 9)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    c.drawCentredString(W / 2, 16, str(i))
    c.save()
    packet.seek(0)
    overlay = PdfReader(packet).pages[0]
    page.merge_page(overlay)
    writer.add_page(page)
with open(pdf_path, 'wb') as f:
    writer.write(f)
"""

    try:
        subprocess.run(
            [str(system_python), '-c', helper_code, str(pdf_path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except Exception:
        return


def _render_pdf_with_soffice(html_path: Path, output_pdf: Path) -> tuple[bool, str]:
    soffice = _find_soffice()
    if not soffice:
        return False, 'LibreOffice/soffice not found'

    try:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            local_html = td_path / html_path.name
            shutil.copy2(html_path, local_html)
            cmd = [soffice, '--headless', '--convert-to', 'pdf', '--outdir', str(td_path), str(local_html)]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            pdf_path = td_path / f'{local_html.stem}.pdf'
            if result.returncode != 0 or not pdf_path.exists():
                detail = (result.stderr or result.stdout or '').strip() or 'unknown soffice failure'
                return False, detail
            output_pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(pdf_path, output_pdf)
            _add_page_numbers(output_pdf)
            return True, 'ok'
    except Exception as e:
        return False, str(e)


def _render_pdf_with_chromium(html_path: Path, output_pdf: Path) -> tuple[bool, str]:
    chromium = _find_chromium()
    if not chromium:
        return False, 'Chromium/Chrome not found'

    try:
        output_pdf.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            chromium,
            '--headless',
            '--disable-gpu',
            '--no-sandbox',
            '--no-pdf-header-footer',
            f'--print-to-pdf={output_pdf}',
            html_path.resolve().as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if result.returncode != 0 or not output_pdf.exists():
            detail = (result.stderr or result.stdout or '').strip() or 'unknown chromium failure'
            return False, detail
        return True, 'ok'
    except Exception as e:
        return False, str(e)


def html_to_pdf(input_html, output_pdf, renderer='auto'):
    html_path = Path(input_html)
    out_path = Path(output_pdf)

    if renderer == 'none':
        return False, 'renderer disabled'

    renderers = []
    if renderer == 'auto':
        renderers = [('chromium', _render_pdf_with_chromium), ('soffice', _render_pdf_with_soffice)]
    elif renderer == 'chromium':
        renderers = [('chromium', _render_pdf_with_chromium)]
    elif renderer == 'soffice':
        renderers = [('soffice', _render_pdf_with_soffice)]
    else:
        return False, f'unknown renderer: {renderer}'

    failures = []
    for name, fn in renderers:
        ok, detail = fn(html_path, out_path)
        if ok:
            print(f'PDF generated: {out_path} (renderer={name})')
            return True, name
        failures.append(f'{name}: {detail}')
    return False, ' | '.join(failures)


def markdown_to_pdf(input_file, output_file, title=None, css_file=None, renderer='auto', html_output=None):
    try:
        md_path = Path(input_file)
        out_path = Path(output_file)
        html_path = Path(html_output) if html_output else out_path.with_suffix('.html')
        table_mode = 'chunked' if renderer == 'soffice' else 'smart'
        if not markdown_to_html(md_path, html_path, title=title, table_mode=table_mode):
            return False

        if renderer == 'none':
            print(f'HTML-only mode complete: {html_path}')
            return True

        ok, detail = html_to_pdf(html_path, out_path, renderer=renderer)
        if ok:
            return True
        print('PDF render skipped or failed.')
        print(f'HTML artifact preserved at: {html_path}')
        print(f'Render detail: {detail}')
        return False
    except Exception as e:
        print(f'Error generating PDF: {e}')
        return False


def main():
    parser = argparse.ArgumentParser(description='Convert Markdown to PDF')
    parser.add_argument('input', help='Input markdown file')
    parser.add_argument('output', help='Output PDF file')
    parser.add_argument('--title', help='Document title')
    parser.add_argument('--css', help='Custom CSS file')
    parser.add_argument('--renderer', choices=['auto', 'chromium', 'soffice', 'none'], default=os.environ.get('OPENCLAW_PDF_RENDERER', 'auto'), help='PDF renderer strategy')
    parser.add_argument('--html-out', help='Optional explicit HTML artifact output path')
    args = parser.parse_args()

    if str(args.output).lower().endswith('.html') and not args.html_out:
        table_mode = 'chunked' if args.renderer == 'soffice' else 'smart'
        success = markdown_to_html(args.input, args.output, title=args.title, table_mode=table_mode)
    else:
        success = markdown_to_pdf(args.input, args.output, args.title, args.css, renderer=args.renderer, html_output=args.html_out)
    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
