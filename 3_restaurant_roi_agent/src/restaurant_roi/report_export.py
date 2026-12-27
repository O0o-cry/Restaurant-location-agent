"""阶段三：后端报告导出（Markdown / HTML）与证据附录。

约束：
- 报告正文来自版本中已保存的确定性报告；本模块只追加候选点位对比与证据附录；
- 不在前端做任何数字计算；证据附录逐条列出 evidence_id、来源、工具、参数、口径、时间、置信度。
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

from restaurant_roi.models import Evidence
from restaurant_roi.calculation_graph import SOURCE_BADGE, SOURCE_LABEL
from restaurant_roi.comparison_v2 import compare_rows

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_EVIDENCE_RE = re.compile(r"\bEV-[0-9A-F]{8}\b")
_BADGE_RE = re.compile(r"\[来源:(user|mock|mcp|assumption|computed)\]")


def _clean_cell(value: Any) -> str:
    text = "—" if value is None or value == "" else str(value)
    text = text.replace("\r", " ").replace("\n", " ").replace("|", "&#124;")
    return text.strip() or "—"


def _fmt_value(row: Evidence) -> tuple[str, str]:
    if row.value_num is not None:
        value = float(row.value_num)
        text = f"{value:,.4f}".rstrip("0").rstrip(".") if abs(value) < 1000 else f"{value:,.2f}"
        return text, row.unit or ""
    return _clean_cell(row.value_text), row.unit or ""


def _source_of(row: Evidence) -> str:
    return str(row.source or row.source_type or "computed")


def _tool_of(row: Evidence) -> str:
    return str(row.tool or row.tool_name or "—")


def _retrieved_of(row: Evidence) -> str:
    return str(row.retrieved_at or row.as_of or "—")


def _params_text(row: Evidence, limit: int = 220) -> str:
    try:
        text = json.dumps(row.params_json or {}, ensure_ascii=False, sort_keys=True)
    except Exception:  # noqa: BLE001
        text = str(row.params_json)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _compare_section(rows: list[dict[str, Any]]) -> list[str]:
    lines = ["", "## 附录 A：候选点位对比（后端结果，非预测）", ""]
    if not rows:
        lines.append("- 本次导出未指定对照点位；可在产品中生成“商场店 vs 社区店”对比后，带对照项目重新导出。")
        return lines
    lines.append("| 候选 | 店型 | 点位 | 位置修正系数 | 中性月营收 | 一次性投入 | 月净现金流 | 回本周期 | 盈亏平衡日均单量 | 综合评分 | 结论 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for row in rows:
        rev = row.get("revenue") or {}
        fin = row.get("finance") or {}
        score = row.get("score") or {}
        loc = row.get("location") or {}
        payback = fin.get("payback_months")
        lines.append(
            "| "
            + " | ".join(
                [
                    _clean_cell(row.get("label")),
                    _clean_cell(row.get("store_type_label")),
                    _clean_cell(row.get("site_id")),
                    _clean_cell(loc.get("location_factor")),
                    _clean_cell((rev.get("neutral") or {}).get("monthly_revenue")),
                    _clean_cell(fin.get("total_initial")),
                    _clean_cell(fin.get("monthly_net_cashflow")),
                    _clean_cell(f"{payback} 个月" if payback is not None else "当前假设下无法回本"),
                    _clean_cell(fin.get("breakeven_daily_orders")),
                    _clean_cell(score.get("total_score")),
                    _clean_cell(score.get("verdict_label")),
                ]
            )
            + " |"
        )
    delta = compare_rows(rows)
    lines.append("")
    lines.append(
        f"- 对比口径：{delta.get('definition', '候选B - 候选A')}；"
        f"月净现金流差 {_clean_cell(delta.get('monthly_net_cashflow_diff'))} 元，"
        f"中性月营收差 {_clean_cell(delta.get('neutral_monthly_revenue_diff'))} 元，"
        f"回本周期差 {_clean_cell(delta.get('payback_months_diff'))} 个月，"
        f"综合评分差 {_clean_cell(delta.get('total_score_diff'))} 分。"
    )
    for row in rows:
        for risk in row.get("risks") or []:
            lines.append(f"- {row.get('label')} 风险：{risk.lstrip('- ').strip()}")
    return lines


def _evidence_appendix(rows: list[Evidence]) -> list[str]:
    lines = [
        "",
        "## 附录 B：证据附录（evidence_id 可追溯）",
        "",
        "> 来源徽标：`[来源:user]` 用户输入；`[来源:mock]` 示例/模拟数据；`[来源:mcp]` 云睿 MCP 查询；"
        "`[来源:assumption]` 模型假设/配置；`[来源:computed]` 确定性计算。",
        "",
        "| 证据编号 | 指标 | 来源 | 数值 | 单位 | 工具/来源名 | 参数 | 口径 | 时间 | 置信度 | 血缘 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        value, unit = _fmt_value(row)
        source = _source_of(row)
        lines.append(
            "| "
            + " | ".join(
                [
                    _clean_cell(row.evidence_id),
                    _clean_cell(f"{row.label}（{row.metric}）"),
                    _clean_cell(f"{SOURCE_BADGE.get(source, '[来源:' + source + ']')} {source}"),
                    _clean_cell(value),
                    _clean_cell(unit),
                    _clean_cell(_tool_of(row)),
                    _clean_cell(_params_text(row)),
                    _clean_cell(row.caliber),
                    _clean_cell(_retrieved_of(row)),
                    _clean_cell(row.confidence),
                    _clean_cell(", ".join(row.lineage_json or []) or "—"),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "---",
            "",
            "## 口径与决策声明",
            "",
            "- 本报告所有数字来自后端确定性计算与证据库；前端只展示与导出，不自行计算。",
            "- 位置指数为相对指数，不是精确人数；TGI 是相对倍数，不是百分比；POI 数量可能包含商场分区，不等同独立门店数；可达圈不按月份统计。",
            "- Mock 数据为示例/模拟数据，不代表真实商圈经营结果；不构成投资建议，不代替用户作出投资决策。",
            "- 签约前请以品牌方最新招商资料、真实租金合同、实地客流核验与专业意见为准。",
        ]
    )
    return lines


def build_export_markdown(
    base_markdown: str,
    evidence_rows: list[Evidence],
    *,
    compare_rows_data: list[dict[str, Any]] | None = None,
) -> str:
    lines = [base_markdown.rstrip(), ""]
    lines.extend(_compare_section(compare_rows_data or []))
    lines.extend(_evidence_appendix(evidence_rows))
    return "\n".join(lines).strip() + "\n"


# ---------------------------------------------------------------- Markdown → HTML
def _inline(text: str) -> str:
    out = html.escape(text, quote=False)
    out = _BADGE_RE.sub(
        lambda m: f'<span class="badge badge-{m.group(1)}">来源:{m.group(1)}</span>',
        out,
    )
    out = _EVIDENCE_RE.sub(lambda m: f'<span class="ev">{m.group(0)}</span>', out)
    out = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", out)
    out = re.sub(r"`([^`]+)`", r"<code>\1</code>", out)
    return out


def _is_table_sep(line: str) -> bool:
    stripped = line.strip().strip("|")
    if "|" not in stripped and not stripped.startswith("---"):
        return False
    cells = [c.strip() for c in stripped.split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c or "---") for c in cells)


def _split_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [c.strip() for c in stripped.split("|")]


def markdown_to_html(markdown_text: str, *, title: str = "餐饮加盟选址与投资测算报告") -> str:
    """不依赖第三方包的轻量 Markdown 渲染，覆盖本项目报告的标题/表格/列表/代码块/引用。"""

    lines = markdown_text.splitlines()
    body: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            i += 1
            code_lines: list[str] = []
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            i += 1
            body.append("<pre><code>" + html.escape("\n".join(code_lines)) + "</code></pre>")
            continue
        heading = _HEADING_RE.match(stripped)
        if heading:
            level = len(heading.group(1))
            body.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < n and _is_table_sep(lines[i + 1]):
            header_cells = _split_row(line)
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            table = ["<table><thead><tr>"]
            table.extend(f"<th>{_inline(c)}</th>" for c in header_cells)
            table.append("</tr></thead><tbody>")
            for row in rows:
                table.append("<tr>")
                for idx in range(len(header_cells)):
                    cell = row[idx] if idx < len(row) else ""
                    table.append(f"<td>{_inline(cell)}</td>")
                table.append("</tr>")
            table.append("</tbody></table>")
            body.append("".join(table))
            continue
        if stripped.startswith(">"):
            quote_lines = []
            while i < n and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip()[1:].strip())
                i += 1
            body.append("<blockquote>" + "<br>".join(_inline(q) for q in quote_lines) + "</blockquote>")
            continue
        if re.match(r"^[-*]\s+", stripped):
            items = []
            while i < n and re.match(r"^[-*]\s+", lines[i].strip()):
                items.append(re.sub(r"^[-*]\s+", "", lines[i].strip()))
                i += 1
            body.append("<ul>" + "".join(f"<li>{_inline(it)}</li>" for it in items) + "</ul>")
            continue
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            body.append("<ol>" + "".join(f"<li>{_inline(it)}</li>" for it in items) + "</ol>")
            continue
        if stripped in {"---", "***"}:
            body.append("<hr>")
            i += 1
            continue
        # 普通段落：合并连续的非空、非特殊行
        para = [stripped]
        i += 1
        while i < n and lines[i].strip():
            nxt = lines[i].strip()
            if (
                _HEADING_RE.match(nxt)
                or nxt.startswith(("|", ">", "```"))
                or re.match(r"^[-*]\s+", nxt)
                or re.match(r"^\d+\.\s+", nxt)
            ):
                break
            para.append(nxt)
            i += 1
        body.append("<p>" + "<br>".join(_inline(p) for p in para) + "</p>")

    css = """
    :root { color-scheme: light; }
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", sans-serif;
           max-width: 1180px; margin: 32px auto; padding: 0 24px; color: #1f2937; line-height: 1.65; background: #fff; }
    h1 { font-size: 28px; border-bottom: 3px solid #0f766e; padding-bottom: 10px; }
    h2 { font-size: 21px; margin-top: 32px; color: #0f4c5c; border-left: 4px solid #0f766e; padding-left: 10px; }
    h3 { font-size: 17px; color: #115e59; }
    blockquote { background: #f0fdfa; border-left: 4px solid #14b8a6; margin: 12px 0; padding: 10px 14px; color: #134e4a; }
    table { border-collapse: collapse; width: 100%; margin: 12px 0 18px; font-size: 13px; }
    th, td { border: 1px solid #d1d5db; padding: 6px 8px; text-align: left; vertical-align: top; word-break: break-word; }
    th { background: #ecfdf5; color: #064e3b; }
    tr:nth-child(even) td { background: #f9fafb; }
    code { background: #f3f4f6; padding: 1px 4px; border-radius: 4px; font-size: 12px; }
    pre { background: #0f172a; color: #e2e8f0; padding: 14px; border-radius: 8px; overflow-x: auto; font-size: 12px; }
    pre code { background: transparent; color: inherit; padding: 0; }
    ul, ol { margin: 8px 0 14px; }
    li { margin: 4px 0; }
    hr { border: 0; border-top: 1px solid #e5e7eb; margin: 28px 0; }
    .badge { display: inline-block; padding: 1px 7px; border-radius: 999px; font-size: 11px; font-weight: 600; margin-right: 3px; }
    .badge-user { background: #dbeafe; color: #1d4ed8; }
    .badge-mock { background: #fef3c7; color: #92400e; }
    .badge-mcp { background: #ede9fe; color: #5b21b6; }
    .badge-assumption { background: #e0e7ff; color: #3730a3; }
    .badge-computed { background: #dcfce7; color: #166534; }
    .ev { font-family: Consolas, Monaco, monospace; font-size: 11px; background: #f1f5f9; padding: 1px 4px; border-radius: 3px; color: #334155; }
    @media print { body { margin: 0; max-width: none; } h2 { break-after: avoid; } table { font-size: 11px; } }
    """.strip()
    return (
        "<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n"
        f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n<title>{html.escape(title)}</title>\n"
        f"<style>{css}</style>\n</head>\n<body>\n" + "\n".join(body) + "\n</body>\n</html>\n"
    )


def export_filename(project_name: str, version_no: int, fmt: str) -> str:
    safe = re.sub(r'[\\/:*?"<>|\s]+', "_", (project_name or "report").strip())[:40] or "report"
    ext = "html" if fmt == "html" else "md"
    return f"{safe}_v{version_no}.{ext}"
