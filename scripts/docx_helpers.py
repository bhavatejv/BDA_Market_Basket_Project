"""Small python-docx helpers for writing the report into the MSRIT template."""
from __future__ import annotations

import copy
import re

from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

FONT = "Times New Roman"
GREY = RGBColor(0x55, 0x55, 0x55)


def _font(run, size=12, bold=None, italic=None, color=None, name=FONT):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    return run


def _spacing(p, before=0, after=6, line=1.0, keep_next=False):
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = line
    pf.keep_with_next = keep_next


def add_rich(p, text, size=12, base_bold=False, color=None):
    """**bold** and `code` inline markup."""
    for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text):
        if not part:
            continue
        if part.startswith("**"):
            _font(p.add_run(part[2:-2]), size, bold=True, color=color)
        elif part.startswith("`"):
            _font(p.add_run(part[1:-1]), size - 1, bold=base_bold, color=color, name="Courier New")
        else:
            _font(p.add_run(part), size, bold=base_bold, color=color)
    return p


class Report:
    def __init__(self, doc):
        self.doc = doc
        self.fig_no = 0
        self.tab_no = 0
        self._bullet_num = None
        self._numbered = []

    # -- structure -------------------------------------------------------
    def new_section(self, margins=1.0):
        sec = self.doc.add_section(WD_SECTION.NEW_PAGE)
        sec.left_margin = sec.right_margin = Inches(margins)
        sec.top_margin = sec.bottom_margin = Inches(0.9)
        # page number in the footer of the content section
        sec.footer.is_linked_to_previous = False
        fp = sec.footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        for t in ("begin", None, "end"):
            r = fp.add_run()
            if t is None:
                instr = OxmlElement("w:instrText")
                instr.set(qn("xml:space"), "preserve")
                instr.text = "PAGE"
                r._r.append(instr)
            else:
                fc = OxmlElement("w:fldChar")
                fc.set(qn("w:fldCharType"), t)
                r._r.append(fc)
            _font(r, 10)
        return sec

    def page_break(self):
        p = self.doc.add_paragraph()
        p.add_run().add_break(WD_BREAK.PAGE)

    def h1(self, text):
        p = self.doc.add_paragraph(style="Heading 1")
        _spacing(p, before=6, after=10, keep_next=True)
        _font(p.add_run(text), 14, bold=True, color=RGBColor(0, 0, 0))
        return p

    def h2(self, text):
        p = self.doc.add_paragraph(style="Heading 2")
        _spacing(p, before=10, after=4, keep_next=True)
        _font(p.add_run(text), 12, bold=True, color=RGBColor(0, 0, 0))
        return p

    def para(self, text, align="justify", size=12, after=6, italic=False, color=None):
        p = self.doc.add_paragraph()
        _spacing(p, after=after)
        p.alignment = {"justify": WD_ALIGN_PARAGRAPH.JUSTIFY, "left": WD_ALIGN_PARAGRAPH.LEFT,
                       "center": WD_ALIGN_PARAGRAPH.CENTER}[align]
        add_rich(p, text, size, color=color)
        if italic:
            for r in p.runs:
                r.italic = True
        return p

    # -- lists -------------------------------------------------------------
    def _ensure_numbering(self):
        if self._bullet_num is not None:
            return
        numbering = self.doc.part.numbering_part.element
        def abstract(aid, fmt, text):
            a = OxmlElement("w:abstractNum")
            a.set(qn("w:abstractNumId"), str(aid))
            lvl = OxmlElement("w:lvl")
            lvl.set(qn("w:ilvl"), "0")
            for tag, val in (("w:start", "1"), ("w:numFmt", fmt), ("w:lvlText", text), ("w:lvlJc", "left")):
                e = OxmlElement(tag)
                e.set(qn("w:val"), val)
                lvl.append(e)
            ppr = OxmlElement("w:pPr")
            ind = OxmlElement("w:ind")
            ind.set(qn("w:left"), "720")
            ind.set(qn("w:hanging"), "360")
            ppr.append(ind)
            lvl.append(ppr)
            if fmt == "bullet":
                rpr = OxmlElement("w:rPr")
                f = OxmlElement("w:rFonts")
                f.set(qn("w:ascii"), "Symbol")
                f.set(qn("w:hAnsi"), "Symbol")
                f.set(qn("w:hint"), "default")
                rpr.append(f)
                lvl.append(rpr)
            a.append(lvl)
            return a
        existing = [int(x.get(qn("w:abstractNumId"))) for x in numbering.findall(qn("w:abstractNum"))]
        base = max(existing, default=0) + 10
        self._abs_bullet, self._abs_num = base, base + 1
        first_num = numbering.find(qn("w:num"))
        for a in (abstract(base, "bullet", ""), abstract(base + 1, "decimal", "%1.")):
            if first_num is not None:
                first_num.addprevious(a)
            else:
                numbering.append(a)
        self._bullet_num = self._new_num(self._abs_bullet)

    def _new_num(self, abstract_id):
        numbering = self.doc.part.numbering_part.element
        ids = [int(x.get(qn("w:numId"))) for x in numbering.findall(qn("w:num"))]
        nid = max(ids, default=0) + 1
        n = OxmlElement("w:num")
        n.set(qn("w:numId"), str(nid))
        a = OxmlElement("w:abstractNumId")
        a.set(qn("w:val"), str(abstract_id))
        n.append(a)
        if abstract_id == getattr(self, "_abs_num", None):
            ov = OxmlElement("w:lvlOverride")
            ov.set(qn("w:ilvl"), "0")
            so = OxmlElement("w:startOverride")
            so.set(qn("w:val"), "1")
            ov.append(so)
            n.append(ov)
        numbering.append(n)
        return nid

    def _list_par(self, text, num_id):
        p = self.doc.add_paragraph(style="List Paragraph")
        _spacing(p, after=3)
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        ppr = p._p.get_or_add_pPr()
        numpr = OxmlElement("w:numPr")
        il = OxmlElement("w:ilvl")
        il.set(qn("w:val"), "0")
        ni = OxmlElement("w:numId")
        ni.set(qn("w:val"), str(num_id))
        numpr.append(il)
        numpr.append(ni)
        ppr.append(numpr)
        add_rich(p, text)
        return p

    def bullets(self, items):
        self._ensure_numbering()
        for t in items:
            self._list_par(t, self._bullet_num)
        self.doc.paragraphs[-1].paragraph_format.space_after = Pt(8)

    def numbered(self, items):
        self._ensure_numbering()
        nid = self._new_num(self._abs_num)
        for t in items:
            self._list_par(t, nid)
        self.doc.paragraphs[-1].paragraph_format.space_after = Pt(8)

    # -- tables / figures ----------------------------------------------------
    def caption(self, kind, text):
        if kind == "Table":
            self.tab_no += 1
            n = self.tab_no
        else:
            self.fig_no += 1
            n = self.fig_no
        p = self.doc.add_paragraph()
        _spacing(p, before=2, after=10, keep_next=(kind == "Table"))
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(p.add_run(f"{kind} {n}: "), 10, bold=True)
        _font(p.add_run(text), 10, italic=True)
        return n

    def table(self, header, rows, widths=None, caption=None, size=10, bold_first_col=False):
        if caption:
            self.caption("Table", caption)
        t = self.doc.add_table(rows=1, cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(header):
            c = t.rows[0].cells[i]
            c.paragraphs[0].text = ""
            add_rich(c.paragraphs[0], str(h), size, base_bold=True)
            shade(c, "D9E2F3")
        for row in rows:
            cells = t.add_row().cells
            for i, v in enumerate(row):
                cells[i].paragraphs[0].text = ""
                add_rich(cells[i].paragraphs[0], str(v), size, base_bold=(bold_first_col and i == 0))
        for r in t.rows:
            for c in r.cells:
                for p in c.paragraphs:
                    _spacing(p, after=0)
        # repeat header row
        trpr = t.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader")
        th.set(qn("w:val"), "true")
        trpr.append(th)
        if widths:
            set_widths(t, widths)
        sp = self.doc.add_paragraph()
        _spacing(sp, after=4)
        return t

    def figure(self, path, caption, width=6.3):
        p = self.doc.add_paragraph()
        _spacing(p, before=4, after=0, keep_next=True)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(path, width=Inches(width))
        self.caption("Figure", caption)

    def code(self, text, size=8.5):
        t = self.doc.add_table(rows=1, cols=1)
        t.style = "Table Grid"
        set_widths(t, [6.5])
        c = t.rows[0].cells[0]
        shade(c, "F3F3F3")
        c.paragraphs[0].text = ""
        lines = text.strip("\n").split("\n")
        for i, line in enumerate(lines):
            p = c.paragraphs[0] if i == 0 else c.add_paragraph()
            _spacing(p, after=0)
            _font(p.add_run(line), size, name="Courier New")
        sp = self.doc.add_paragraph()
        _spacing(sp, after=4)

    def placeholder(self, text, height_in=2.2):
        """A shaded box telling the student where to paste a screenshot."""
        t = self.doc.add_table(rows=1, cols=1)
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        set_widths(t, [6.0])
        c = t.rows[0].cells[0]
        shade(c, "FFF4E5")
        tr = t.rows[0]._tr.get_or_add_trPr()
        h = OxmlElement("w:trHeight")
        h.set(qn("w:val"), str(int(height_in * 1440)))
        tr.append(h)
        c.paragraphs[0].text = ""
        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(c.paragraphs[0].add_run("[ Insert screenshot ]"), 11, bold=True, color=RGBColor(0xB4, 0x5F, 0x06))
        p2 = c.add_paragraph()
        p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(p2.add_run(text), 10, italic=True, color=GREY)
        sp = self.doc.add_paragraph()
        _spacing(sp, after=4)


def shade(cell, hex_fill):
    tcpr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), hex_fill)
    tcpr.append(sh)


def set_cell_text(cell, text, size=11, bold=False):
    p = cell.paragraphs[0]
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    _font(p.add_run(text), size, bold=bold)


def set_widths(t, widths):
    """Fixed column widths that Word and LibreOffice both honour."""
    t.autofit = False
    tblpr = t._tbl.tblPr
    lay = OxmlElement("w:tblLayout")
    lay.set(qn("w:type"), "fixed")
    tblpr.append(lay)
    tw = tblpr.find(qn("w:tblW"))
    if tw is None:
        tw = OxmlElement("w:tblW")
        tblpr.append(tw)
    tw.set(qn("w:type"), "dxa")
    tw.set(qn("w:w"), str(int(sum(widths) * 1440)))
    grid = t._tbl.tblGrid
    for gc, w in zip(grid.findall(qn("w:gridCol")), widths):
        gc.set(qn("w:w"), str(int(w * 1440)))
    for r in t.rows:
        for c, w in zip(r.cells, widths):
            c.width = Inches(w)
