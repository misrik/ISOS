"""Генератор звітів: content-модуль -> HTML -> PDF (Chrome) і DOCX (python-docx).

  venv/bin/python build.py <content_module> <номер ЛР> "<тема>"
  OUT_DIR, OUT_NAME, NO_DOCX=1 – необов'язкові змінні середовища
"""
import importlib
import os
import re
import sys
from html import escape
from pathlib import Path

from PIL import Image

SP = Path(__file__).parent
sys.path.insert(0, str(SP))

CONTENT = sys.argv[1] if len(sys.argv) > 1 else "content2"
LAB = sys.argv[2] if len(sys.argv) > 2 else "2"
TOPIC = sys.argv[3] if len(sys.argv) > 3 else "Оркестрація та хореографія мікросервісів"
C = importlib.import_module(CONTENT).C

OUT_DIR = Path(os.getenv("OUT_DIR", "/Users/polinka/soa"))
NAME = os.getenv("OUT_NAME", f"СОА Козлова КН-61мн ЛР{LAB}")

TITLE = {
    "top": ["МІНІСТЕРСТВО ОСВІТИ І НАУКИ УКРАЇНИ",
            "НАЦІОНАЛЬНИЙ ТЕХНІЧНИЙ УНІВЕРСИТЕТ УКРАЇНИ",
            "«КИЇВСЬКИЙ ПОЛІТЕХНІЧНИЙ ІНСТИТУТ ім. ІГОРЯ СІКОРСЬКОГО»",
            "Навчально-науковий інститут прикладного системного аналізу",
            "Кафедра системного проектування"],
    "lab": f"ЛАБОРАТОРНА РОБОТА №{LAB}",
    "disc": "з дисципліни «Інтелектуальні сервіс-орієнтовані системи»",
    "topic": f"на тему: «{TOPIC}»",
    "who": [("Виконала:", ["Студентка гр. КН-61мн", "Козлова Поліна Павлівна"]),
            ("Перевірив:", ["Асистент каф. СП НН ІПСА", "Орловський А.В."])],
    "city": "Київ – 2026",
}

INLINE = re.compile(r"(\*\*.+?\*\*|`.+?`)")
ZW = re.compile(r"([./_,|])(?=[A-Za-z{#*])")


def soft(s):
    """Дозволені місця переносу в таблицях: після . / _ , |"""
    return ZW.sub(lambda m: m.group(1) + "​", s)


def tokens(s):
    for part in INLINE.split(s):
        if not part:
            continue
        if part.startswith("**"):
            yield "b", part[2:-2]
        elif part.startswith("`"):
            yield "c", part[1:-1]
        else:
            yield "t", part


CYR = re.compile("[А-Яа-яІіЇїЄєҐґ]")
_CMT = re.compile(r"(\s+(#|--|//)\s.*)$")
_DOC = re.compile(r'^\s*(\\?"\\?"\\?"|\'\'\').*(\\?"\\?"\\?"|\'\'\')\s*$')


def clean_code(text):
    """Code blocks in the report: no Ukrainian comments or docstrings."""
    out = []
    for line in text.split("\n"):
        if CYR.search(line):
            t = line.strip()
            if t.startswith(("#", "--", "//")) or _DOC.match(line):
                continue
            m = _CMT.search(line)
            if m and CYR.search(m.group(1)):
                line = line[:m.start()].rstrip()
        out.append(line)
    return "\n".join(out)


def number(blocks):
    fig = tab = 0
    out = []
    for b in blocks:
        if b[0] == "img":
            fig += 1
            out.append(b + (fig,))
        elif b[0] == "table":
            tab += 1
            out.append(b + (tab,))
        else:
            out.append(b)
    return out


BLOCKS = number([(b[0], clean_code(b[1])) + tuple(b[2:]) if b[0] == "code" else b for b in C])


# ======================================================================= HTML -> PDF
def h_inline(s):
    r = []
    for k, t in tokens(s):
        t = escape(t)
        r.append(f"<b>{t}</b>" if k == "b" else f"<code>{t}</code>" if k == "c" else t)
    return "".join(r)


CSS = """
@page { size: A4; margin: 2cm 1.5cm 2cm 2.5cm;
  @bottom-center { content: counter(page); font-family: 'Times New Roman'; font-size: 12pt; } }
@page :first { @bottom-center { content: none; } }
html { -webkit-print-color-adjust: exact; }
body { font-family: 'Times New Roman', Times, serif; font-size: 14pt; line-height: 1.5; margin: 0; color: #000; }
p { margin: 0; text-align: justify; text-indent: 1.25cm; }
p.ni { text-indent: 0; }
code { font-family: 'Courier New', monospace; font-size: 12pt; }
.hc { text-align: center; font-weight: bold; margin: 12pt 0 6pt; text-indent: 0; }
.task { font-weight: bold; text-indent: 0; margin: 14pt 0 4pt; text-align: justify; break-after: avoid; }
.sub { font-weight: bold; text-indent: 1.25cm; margin: 10pt 0 2pt; break-after: avoid; }
ul, ol { margin: 0; padding-left: 0; list-style: none; }
li { text-align: justify; margin-left: 1.25cm; text-indent: -0.6cm; padding-left: 0.6cm; }
ol { counter-reset: n; }
ol li { counter-increment: n; text-indent: -0.75cm; padding-left: 0.75cm; }
ol li::before { content: counter(n) ". "; display: inline-block; width: 0.75cm; text-indent: 0; }
ul li::before { content: "– "; display: inline-block; width: 0.6cm; text-indent: 0; }
figure { margin: 8pt 0 8pt; text-align: center; break-inside: avoid; }
figure img { max-width: 100%; display: block; margin: 0 auto 4pt; border: 0.5pt solid #bbb; }
figcaption { font-size: 14pt; line-height: 1.3; text-align: center; }
.tcap { text-indent: 0; margin-top: 8pt; text-align: left; break-after: avoid; }
table { border-collapse: collapse; width: 100%; table-layout: fixed; overflow-wrap: break-word; hyphens: manual;
        font-size: 12pt; line-height: 1.2; margin-bottom: 8pt; }
td, th { border: 0.75pt solid #000; padding: 2pt 4pt; vertical-align: top; text-align: left; }
th { font-weight: bold; text-align: center; }
tr { break-inside: avoid; }
td code { font-size: 11pt; }
pre { overflow-wrap: anywhere; font-family: 'Courier New', monospace; font-size: 9pt; line-height: 1.2;
      background: #f6f6f6; border: 0.75pt solid #999; padding: 5pt 7pt; margin: 6pt 0 8pt; white-space: pre-wrap;
      break-inside: avoid; }
.break { break-after: page; }
.title { height: 25.5cm; position: relative; font-size: 14pt; line-height: 1.15; break-after: page; }
.title .top { text-align: center; }
.title .lab { text-align: center; margin-top: 3.6cm; }
.title .lab b { display: block; margin-bottom: 12pt; }
.title .lab div { margin-bottom: 12pt; }
.title .who { margin: 3.2cm 0 0 9.4cm; }
.title .who div { margin-bottom: 14pt; }
.title .city { position: absolute; bottom: 0.4cm; width: 100%; text-align: center; }
"""


def html():
    parts = [f"<!doctype html><html lang='uk'><head><meta charset='utf-8'><title>{NAME}</title>"
             f"<style>{CSS}</style></head><body>"]
    for b in BLOCKS:
        k = b[0]
        if k == "title":
            t = TITLE
            who = "".join(f"<div><b>{h}</b><br>{'<br>'.join(ls)}</div>" for h, ls in t["who"])
            parts.append(f"<div class='title'><div class='top'>{'<br>'.join(t['top'])}</div>"
                         f"<div class='lab'><b>{t['lab']}</b><div>{t['disc']}</div><div>{t['topic']}</div></div>"
                         f"<div class='who'>{who}</div><div class='city'>{t['city']}</div></div>")
        elif k == "p":
            parts.append(f"<p>{h_inline(b[1])}</p>")
        elif k == "pni":
            parts.append(f"<p class='ni'>{h_inline(b[1])}</p>")
        elif k == "hc":
            parts.append(f"<p class='hc'>{h_inline(b[1])}</p>")
        elif k == "task":
            parts.append(f"<p class='task'>{h_inline(b[1])}</p>")
        elif k == "sub":
            parts.append(f"<p class='sub'>{h_inline(b[1])}</p>")
        elif k in ("ul", "ol"):
            parts.append(f"<{k}>" + "".join(f"<li>{h_inline(x)}</li>" for x in b[1]) + f"</{k}>")
        elif k == "code":
            parts.append(f"<pre>{escape(b[1])}</pre>")
        elif k == "img":
            _, f, cap, w, n = b
            parts.append(f"<figure><img src='{(SP / f).as_uri()}' style='width:{w}cm'>"
                         f"<figcaption>Рисунок {n} – {escape(cap)}</figcaption></figure>")
        elif k == "table":
            _, cap, head, rows, widths, n = b
            tot = sum(widths)
            cols = "".join(f"<col style='width:{100 * w / tot:.1f}%'>" for w in widths)
            th = "".join(f"<th>{h_inline(h)}</th>" for h in head)
            trs = "".join("<tr>" + "".join(f"<td>{h_inline(soft(c))}</td>" for c in r) + "</tr>" for r in rows)
            parts.append(f"<p class='tcap'>Таблиця {n} – {escape(cap)}</p><table><colgroup>{cols}</colgroup>"
                         f"<thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table>")
        elif k == "break":
            parts.append("<div class='break'></div>")
    parts.append("</body></html>")
    return "".join(parts)


def build_pdf():
    from playwright.sync_api import sync_playwright
    page_html = SP / f"report{LAB}.html"
    page_html.write_text(html(), encoding="utf-8")
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        pg = b.new_page()
        pg.set_viewport_size({"width": 643, "height": 900})     # 17 см при 96 dpi
        pg.goto(page_html.as_uri())
        pg.wait_for_timeout(500)
        pg.pdf(path=str(OUT_DIR / f"{NAME}.pdf"), format="A4", prefer_css_page_size=True, print_background=True)
        b.close()


# ======================================================================= DOCX
def build_docx():
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt

    doc = Document()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21)
    sec.top_margin = sec.bottom_margin = Cm(2)
    sec.left_margin, sec.right_margin = Cm(2.5), Cm(1.5)
    sec.different_first_page_header_footer = True
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(14)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    st.paragraph_format.line_spacing = 1.5
    st.paragraph_format.space_after = Pt(0)
    st.paragraph_format.space_before = Pt(0)

    fp = sec.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = fp.add_run()
    for tag, txt in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            el = OxmlElement("w:fldChar"); el.set(qn("w:fldCharType"), tag)
        else:
            el = OxmlElement("w:instrText"); el.set(qn("xml:space"), "preserve"); el.text = txt
        r._r.append(el)
    r.font.size = Pt(12)

    def runs(p, s, size=None):
        for k, t in tokens(s):
            rr = p.add_run(t)
            if k == "b":
                rr.bold = True
            if k == "c":
                rr.font.name = "Courier New"
                rr._element.rPr.rFonts.set(qn("w:hAnsi"), "Courier New")
                rr.font.size = Pt(12 if size is None else size - 1)
            elif size:
                rr.font.size = Pt(size)

    def para(s="", align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent=True, bold=False, before=0, after=0, keep=False):
        p = doc.add_paragraph()
        p.alignment = align
        p.paragraph_format.first_line_indent = Cm(1.25) if indent else Cm(0)
        p.paragraph_format.space_before = Pt(before)
        p.paragraph_format.space_after = Pt(after)
        if keep:
            p.paragraph_format.keep_with_next = True
        runs(p, f"**{s}**" if bold and s else s)
        return p

    def shade(cell, color):
        tcPr = cell._tc.get_or_add_tcPr()
        sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), color)
        tcPr.append(sh)

    for b in BLOCKS:
        k = b[0]
        if k == "title":
            t = TITLE
            for line in t["top"]:
                p = para(line, WD_ALIGN_PARAGRAPH.CENTER, False); p.paragraph_format.line_spacing = 1.15
            for _ in range(6):
                para("", indent=False)
            para(t["lab"], WD_ALIGN_PARAGRAPH.CENTER, False, bold=True, after=8)
            para(t["disc"], WD_ALIGN_PARAGRAPH.CENTER, False, after=8)
            para(t["topic"], WD_ALIGN_PARAGRAPH.CENTER, False)
            for _ in range(5):
                para("", indent=False)
            for h, ls in t["who"]:
                for line in [f"**{h}**"] + ls:
                    p = para(line, WD_ALIGN_PARAGRAPH.LEFT, False)
                    p.paragraph_format.left_indent = Cm(9.4)
                    p.paragraph_format.line_spacing = 1.15
                para("", indent=False)
            for _ in range(5):
                para("", indent=False)
            p = para(t["city"], WD_ALIGN_PARAGRAPH.CENTER, False)
            p.runs[-1].add_break(WD_BREAK.PAGE)
        elif k == "p":
            para(b[1])
        elif k == "pni":
            para(b[1], indent=False)
        elif k == "hc":
            para(b[1], WD_ALIGN_PARAGRAPH.CENTER, False, bold=True, before=8, after=4, keep=True)
        elif k == "task":
            para(b[1], indent=False, bold=True, before=10, after=2, keep=True)
        elif k == "sub":
            para(b[1], bold=True, before=6, keep=True)
        elif k in ("ul", "ol"):
            for i, x in enumerate(b[1], 1):
                p = doc.add_paragraph()
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                pfm = p.paragraph_format
                hang = 0.75 if k == "ol" else 0.6
                pfm.left_indent = Cm(1.25 + hang - 0.6)
                pfm.first_line_indent = Cm(-hang)
                pfm.tab_stops.add_tab_stop(Cm(1.25 + hang - 0.6))
                p.add_run(f"{i}.\t" if k == "ol" else "–\t")
                runs(p, x)
        elif k == "code":
            tbl = doc.add_table(rows=1, cols=1)
            tbl.style = "Table Grid"
            cell = tbl.rows[0].cells[0]
            shade(cell, "F6F6F6")
            for i, line in enumerate(b[1].split("\n")):
                p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
                p.paragraph_format.line_spacing = 1.0
                p.paragraph_format.first_line_indent = Cm(0)
                rr = p.add_run(line)
                rr.font.name = "Courier New"
                rr._element.rPr.rFonts.set(qn("w:hAnsi"), "Courier New")
                rr.font.size = Pt(9)
            para("", indent=False).paragraph_format.line_spacing = 0.8
        elif k == "img":
            _, f, cap, w, n = b
            path = SP / f
            iw, ih = Image.open(path).size
            width = Cm(w)
            if w * ih / iw > 23.0:
                width = Cm(23.0 * iw / ih)
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.line_spacing = 1.0
            p.add_run().add_picture(str(path), width=width)
            c = para(f"Рисунок {n} – {cap}", WD_ALIGN_PARAGRAPH.CENTER, False, after=6)
            c.paragraph_format.line_spacing = 1.15
        elif k == "table":
            _, cap, head, rows, widths, n = b
            para(f"Таблиця {n} – {cap}", WD_ALIGN_PARAGRAPH.LEFT, False, before=6, keep=True)
            tbl = doc.add_table(rows=1 + len(rows), cols=len(head))
            tbl.style = "Table Grid"
            tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
            scale = 16.5 / sum(widths)
            for ri, row in enumerate([head] + rows):
                for ci, val in enumerate(row):
                    cell = tbl.rows[ri].cells[ci]
                    cell.width = Cm(widths[ci] * scale)
                    p = cell.paragraphs[0]
                    p.paragraph_format.line_spacing = 1.0
                    p.paragraph_format.first_line_indent = Cm(0)
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER if ri == 0 else WD_ALIGN_PARAGRAPH.LEFT
                    runs(p, f"**{val}**" if ri == 0 else soft(val), size=12)
            para("", indent=False).paragraph_format.line_spacing = 0.8
        elif k == "break":
            doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    doc.core_properties.title = NAME
    doc.core_properties.author = "Козлова Поліна Павлівна"
    doc.save(str(OUT_DIR / f"{NAME}.docx"))


if __name__ == "__main__":
    build_pdf()
    if os.getenv("NO_DOCX") != "1":
        build_docx()
    print("built", NAME)
