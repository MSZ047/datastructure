# -*- coding: utf-8 -*-
"""python-docx 报告排版辅助函数（方案三报告生成器共用）。

所有函数只操作传入的 docx 对象，不读写全局文档，便于分模块构建报告。
"""
from __future__ import annotations

import copy
import re
from pathlib import Path

from docx.enum.table import WD_ALIGN_VERTICAL
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from docx.table import _Cell
from docx.text.paragraph import Paragraph
from docx.text.run import Run

ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = ROOT / "report" / "figures"

BODY_FONT = "宋体"
CODE_FONT = "Consolas"
SYMBOL_FONT = "Segoe UI Symbol"

DARK = "1F2937"
NAVY = "19354D"
MUTED = "42647D"
CAPTION = "597286"
CODE_COLOR = "0B4F6C"
HEADER_FILL = "204D75"
ROW_FILL_A = "EAF1F7"
ROW_FILL_B = "F6F9FB"
WHITE = "FFFFFF"

ALIGN = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
    "distribute": WD_ALIGN_PARAGRAPH.DISTRIBUTE,
}
VALIGN = {
    "top": WD_ALIGN_VERTICAL.TOP,
    "center": WD_ALIGN_VERTICAL.CENTER,
    "bottom": WD_ALIGN_VERTICAL.BOTTOM,
}

_TOKEN_RE = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")


# --------------------------------------------------------------------------- 字体与文本
def apply_rfonts(run, ascii_font: str, east_asia: str | None = None):
    run.font.name = ascii_font
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), ascii_font)
    rFonts.set(qn("w:hAnsi"), ascii_font)
    rFonts.set(qn("w:eastAsia"), east_asia or ascii_font)
    rFonts.set(qn("w:cs"), ascii_font)


def set_run(run, size: float | None = None, color: str | None = None, bold: bool = False,
            ascii_font: str = BODY_FONT, east_asia: str = BODY_FONT, italic: bool = False):
    apply_rfonts(run, ascii_font, east_asia)
    if size is not None:
        run.font.size = Pt(size)
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)
    run.font.bold = bool(bold)
    run.font.italic = bool(italic)
    return run


def add_rich(par: Paragraph, text: str, size: float = 10.2, color: str = DARK, bold: bool = False,
             ascii_font: str = BODY_FONT, east_asia: str = BODY_FONT):
    """支持 **加粗** 与 `代码` 两种行内标记。"""
    for part in _TOKEN_RE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) >= 4:
            # 加粗块内部可能还嵌套 `代码`，递归解析，避免把反引号原样留下
            add_rich(par, part[2:-2], size=size, color=color, bold=True,
                     ascii_font=ascii_font, east_asia=east_asia)
        elif part.startswith("`") and part.endswith("`") and len(part) >= 3:
            r = par.add_run(part[1:-1])
            set_run(r, max(size - 0.6, 7.6), CODE_COLOR, bold, CODE_FONT, east_asia)
        else:
            r = par.add_run(part)
            set_run(r, size, color, bold, ascii_font, east_asia)


# --------------------------------------------------------------------------- 单元格基础操作
def set_cell_shading(cell: _Cell, fill: str | None):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.find(qn("w:shd"))
    if fill is None:
        if shd is not None:
            tcPr.remove(shd)
        return
    if shd is None:
        shd = OxmlElement("w:shd")
        tcPr.append(shd)
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)


def clear_cell(cell: _Cell):
    """删除单元格内所有段落/表格，仅保留 tcPr（边框、底纹、宽度、合并属性）。"""
    tc = cell._tc
    for child in list(tc):
        if child.tag != qn("w:tcPr"):
            tc.remove(child)


def _new_par(cell: _Cell):
    p_el = OxmlElement("w:p")
    cell._tc.append(p_el)
    return Paragraph(p_el, cell)


def add_par(cell: _Cell, text: str = "", size: float = 10.2, color: str = DARK,
            align: str = "justify", line: float = 1.14, before: float = 1.0, after: float = 2.0,
            bold: bool = False, first_line_indent: float | None = None, left_indent: float | None = None,
            keep_with_next: bool = False, ascii_font: str = BODY_FONT, east_asia: str = BODY_FONT,
            line_exact: float | None = None) -> Paragraph:
    par = _new_par(cell)
    pf = par.paragraph_format
    pf.alignment = ALIGN.get(align, WD_ALIGN_PARAGRAPH.JUSTIFY)
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if line_exact is not None:
        pf.line_spacing = Pt(line_exact)
    else:
        pf.line_spacing = line
    if first_line_indent is not None:
        pf.first_line_indent = Pt(first_line_indent)
    if left_indent is not None:
        pf.left_indent = Pt(left_indent)
    pf.keep_with_next = bool(keep_with_next)
    if text:
        add_rich(par, text, size, color, bold, ascii_font, east_asia)
    return par


def add_code(cell: _Cell, code: str, size: float = 8.2, color: str = DARK, line: float = 1.04,
             before: float = 0.0, after: float = 0.0):
    for raw in code.split("\n"):
        par = add_par(cell, "", size=size, color=color, align="left", line=line,
                      before=before, after=after)
        r = par.add_run(raw if raw else " ")
        set_run(r, size, color, False, CODE_FONT, BODY_FONT)


def add_bullet(cell: _Cell, text: str, size: float = 10.2, color: str = DARK, line: float = 1.14,
               before: float = 0.6, after: float = 1.4, indent: float = 10.0):
    return add_par(cell, "• " + text, size=size, color=color, align="justify", line=line,
                   before=before, after=after, left_indent=indent, first_line_indent=-indent)


def add_caption(cell: _Cell, text: str, size: float = 9.0, color: str = CAPTION,
                before: float = 1.5, after: float = 2.5, align: str = "center"):
    return add_par(cell, text, size=size, color=color, align=align, line=1.08,
                   before=before, after=after)


def add_image_par(cell: _Cell, image: Path | str, width_in: float, before: float = 2.0, after: float = 2.0,
                  keep_with_next: bool = False):
    par = _new_par(cell)
    pf = par.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = 1.0
    pf.keep_with_next = bool(keep_with_next)
    run = par.add_run()
    run.add_picture(str(image), width=Inches(width_in))
    return par


# --------------------------------------------------------------------------- 块填充
def _add_block(cell: _Cell, block, defaults: dict):
    if isinstance(block, str):
        lines = block.split("\n")
        for line in lines:
            if line == "":
                add_par(cell, "", size=4, before=0, after=0, line=1.0)
            else:
                add_par(cell, line, **defaults)
        return
    kind = block[0]
    if kind == "code":
        add_code(cell, block[1], size=block[2] if len(block) > 2 else 8.2)
    elif kind == "bullet":
        add_bullet(cell, block[1], size=defaults.get("size", 10.2), color=defaults.get("color", DARK))
    elif kind == "caption":
        add_caption(cell, block[1])
    elif kind == "image":
        add_image_par(cell, block[1], block[2])
    elif kind == "p":
        kw = dict(defaults)
        if len(block) > 2 and isinstance(block[2], dict):
            kw.update(block[2])
        add_par(cell, block[1], **kw)
    elif kind == "spacer":
        add_par(cell, "", size=1, before=0, after=0, line=1.0)
    else:
        raise ValueError(f"unknown block kind: {kind}")


def fill_placeholder(cell: _Cell, blocks, size: float = 10.2, color: str = DARK, line: float = 1.18,
                     align: str = "justify", fill: str = WHITE, valign: str = "top"):
    clear_cell(cell)
    set_cell_shading(cell, fill)
    cell.vertical_alignment = VALIGN.get(valign, WD_ALIGN_VERTICAL.TOP)
    defaults = dict(size=size, color=color, align=align, line=line, before=1.2, after=2.6)
    if isinstance(blocks, str):
        blocks = [blocks]
    for b in blocks:
        _add_block(cell, b, defaults)


def fill_data(cell: _Cell, blocks, size: float = 10.0, color: str = NAVY, line: float = 1.10,
              align: str = "left", fill: str | None = None, valign: str = "top",
              bold: bool = False, before: float = 0.8, after: float = 1.4):
    clear_cell(cell)
    if fill is not None:
        set_cell_shading(cell, fill)
    cell.vertical_alignment = VALIGN.get(valign, WD_ALIGN_VERTICAL.TOP)
    defaults = dict(size=size, color=color, align=align, line=line, before=before, after=after, bold=bold)
    if isinstance(blocks, str):
        blocks = [blocks]
    for b in blocks:
        _add_block(cell, b, defaults)


def fill_header(cell: _Cell, text: str | None = None):
    if text is None:
        text = cell.text.strip()
    clear_cell(cell)
    set_cell_shading(cell, HEADER_FILL)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    for i, line in enumerate(str(text).split("\n")):
        add_par(cell, line, size=10.0, color=WHITE, align="center", line=1.04,
                before=1.0, after=1.0, bold=True)


def header_texts(row):
    """读取一行各列文本（合并单元格去重），在清空前调用。"""
    seen, texts = set(), []
    for c in row.cells:
        key = id(c._tc)
        if key in seen:
            continue
        seen.add(key)
        texts.append(c.text.strip())
    return texts


def fill_header_row(table, overrides: dict[int, str] | None = None):
    overrides = overrides or {}
    row = table.rows[0]
    texts = header_texts(row)
    seen = set()
    for ci, c in enumerate(row.cells):
        key = id(c._tc)
        if key in seen:
            continue
        seen.add(key)
        txt = overrides.get(ci, texts[len(seen) - 1] if len(seen) - 1 < len(texts) else c.text.strip())
        fill_header(c, txt)
    set_repeat_header(row)


# --------------------------------------------------------------------------- 行操作
def set_repeat_header(row):
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:tblHeader")) is None:
        trPr.append(OxmlElement("w:tblHeader"))


def no_split_rows(table, start_row: int = 1):
    """禁止表格行在分页处被从中间拆开（整行移到下一页）。"""
    for row in list(table.rows)[start_row:]:
        trPr = row._tr.get_or_add_trPr()
        if trPr.find(qn("w:cantSplit")) is None:
            trPr.append(OxmlElement("w:cantSplit"))


def set_row_fill(row, fill: str | None):
    seen = set()
    for cell in row.cells:
        key = id(cell._tc)
        if key in seen:
            continue
        seen.add(key)
        set_cell_shading(cell, fill)


def clone_row(table, src_idx: int):
    tr = copy.deepcopy(table.rows[src_idx]._tr)
    table._tbl.append(tr)
    return table.rows[-1]


def delete_row(table, idx: int):
    tr = table.rows[idx]._tr
    tr.getparent().remove(tr)


def ensure_rows(table, n_data: int):
    """保证表体至少有 n_data 行（不含表头）；不足时复制最后一行。"""
    while len(table.rows) - 1 < n_data:
        clone_row(table, len(table.rows) - 1)


def fill_data_row(table, row_idx: int, values, size: float = 10.0, line: float = 1.10,
                  aligns=None, colors=None, fills: bool = True, valigns=None, bolds=None):
    ncol = len(table.columns)
    if fills:
        set_row_fill(table.rows[row_idx], ROW_FILL_A if row_idx % 2 == 1 else ROW_FILL_B)
    for ci in range(ncol):
        val = values[ci] if ci < len(values) else ""
        cell = table.cell(row_idx, ci)
        al = aligns[ci] if aligns else ("center" if len(str(val)) <= 12 else "left")
        co = colors[ci] if colors else NAVY
        va = valigns[ci] if valigns else ("center" if len(str(val)) <= 12 else "top")
        bd = bool(bolds[ci]) if bolds else False
        fill_data(cell, val, size=size, color=co, line=line, align=al, fill=None, valign=va, bold=bd)


def fill_matrix(table, matrix, size: float = 10.0, first_col_left: bool = True,
                last_row: bool = True, last_col: bool = True, bold_totals: bool = True):
    """用于混淆矩阵：matrix 为全部行（含表头行）。"""
    ncol = len(table.columns)
    for ri in range(1, len(table.rows)):
        vals = matrix[ri]
        set_row_fill(table.rows[ri], ROW_FILL_A if ri % 2 == 1 else ROW_FILL_B)
        for ci in range(ncol):
            cell = table.cell(ri, ci)
            txt = str(vals[ci]) if ci < len(vals) else ""
            is_total = (last_row and ri == len(table.rows) - 1) or (last_col and ci == ncol - 1)
            align = "left" if (ci == 0 and first_col_left) else "center"
            fill_data(cell, txt, size=size, color=NAVY, line=1.06, align=align,
                      valign="center", bold=bool(is_total and bold_totals))


# --------------------------------------------------------------------------- 合并/图片/插入
def merge_stacked_table(table, header_text: str, images: list[tuple[str, float, str | None]]):
    """把 2×2 表变成单列堆叠：合并表头行两列；合并图片行两列，纵向排图片。
    images: [(图片文件名, 宽度英寸, 可选小说明), ...]
    """
    table.cell(0, 0).merge(table.cell(0, 1))
    table.cell(1, 0).merge(table.cell(1, 1))
    hc = table.cell(0, 0)
    clear_cell(hc)
    set_cell_shading(hc, HEADER_FILL)
    hc.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    add_par(hc, header_text, size=9.8, color=WHITE, align="center", line=1.06, before=2.0, after=2.0, bold=True)
    ic = table.cell(1, 0)
    clear_cell(ic)
    set_cell_shading(ic, WHITE)
    ic.vertical_alignment = WD_ALIGN_VERTICAL.TOP
    for i, (fname, width, note) in enumerate(images):
        add_image_par(ic, FIG_DIR / fname, width, before=3.0 if i == 0 else 9.0, after=1.5)
        if note:
            add_caption(ic, note, size=8.8, color=CAPTION, before=0.5, after=5.0)


def insert_figure_after(doc, anchor, image: Path | str, width_in: float, caption: str,
                        before: float = 6.0, after: float = 2.0, size: float = 9.0):
    p_el = OxmlElement("w:p")
    anchor.addnext(p_el)
    par = Paragraph(p_el, doc)
    pf = par.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = 1.0
    pf.keep_with_next = True
    run = par.add_run()
    run.add_picture(str(image), width=Inches(width_in))
    cap_el = OxmlElement("w:p")
    p_el.addnext(cap_el)
    cap = Paragraph(cap_el, doc)
    cpf = cap.paragraph_format
    cpf.alignment = WD_ALIGN_PARAGRAPH.CENTER
    cpf.space_before = Pt(1.0)
    cpf.space_after = Pt(6.0)
    cpf.line_spacing = 1.08
    add_rich(cap, caption, size, CAPTION, False)
    return par, cap


# --------------------------------------------------------------------------- 段落编辑
def clear_para_runs(par: Paragraph):
    for child in list(par._p):
        if child.tag != qn("w:pPr"):
            par._p.remove(child)


def set_para_rich(par: Paragraph, text: str, size: float = 10.5, color: str = MUTED, bold: bool = False):
    clear_para_runs(par)
    add_rich(par, text, size, color, bold)


def replace_keep_style(par: Paragraph, text: str):
    """保留第一个 run 的 rPr，只替换文本；用于 Heading 2 等带样式段落。"""
    runs = par.runs
    if not runs:
        r = par.add_run(text)
        return r
    r0 = runs[0]
    r0.text = text
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
    return r0


def insert_para_after(doc, anchor_par: Paragraph, text: str, like_par: Paragraph | None = None,
                      size: float = 10.5, color: str = MUTED):
    new_p = OxmlElement("w:p")
    src = like_par if like_par is not None else anchor_par
    pPr = src._p.find(qn("w:pPr"))
    if pPr is not None:
        new_p.append(copy.deepcopy(pPr))
    anchor_par._p.addnext(new_p)
    par = Paragraph(new_p, doc)
    add_rich(par, text, size, color, False)
    return par


def set_page_break_before(par: Paragraph):
    par.paragraph_format.page_break_before = True


def set_cell_margins(cell: _Cell, top: float = 40, start: float = 70, bottom: float = 40, end: float = 70):
    """单元格内边距（twips）。模板默认约 0.08in；需要紧凑时调用。"""
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = tcPr.find(qn("w:tcMar"))
    if tcMar is None:
        tcMar = OxmlElement("w:tcMar")
        tcPr.append(tcMar)
    for tag, val in (("w:top", top), ("w:start", start), ("w:bottom", bottom), ("w:end", end)):
        el = tcMar.find(qn(tag))
        if el is None:
            el = OxmlElement(tag)
            tcMar.append(el)
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
