"""Build the ScreenSense final presentation on the UNC Charlotte template (GLPilot_UNCC.pptx).

Keeps the template's masters, theme and background images; replaces all slides.
"""
import io
import json
import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

TEMPLATE = Path(sys.argv[1])
IMG = Path(sys.argv[2])
OUT = Path(sys.argv[3])

GREEN, INK, GRAY = "005035", "101820", "5B6670"
ROW_ALT, ROW_HI = "F2F4F3", "E8E2CF"   # light gray band, light Niner-gold tint for our row
A = "http://schemas.openxmlformats.org/drawingml/2006/main"

prs = Presentation(str(TEMPLATE))


def bg_blob(slide):
    blip = slide._element.find(".//" + qn("p:bg") + "//" + qn("a:blip"))
    return slide.part.related_part(blip.get(qn("r:embed"))).blob


TITLE_BG, CONTENT_BG = bg_blob(prs.slides[0]), bg_blob(prs.slides[1])
lst = prs.slides._sldIdLst
for sid in list(lst):
    rid = sid.get(qn("r:id"))
    lst.remove(sid)
    prs.part.drop_rel(rid)
BLANK = [l for l in prs.slide_layouts if l.name == "BLANK"][0]


# ------------------------------------------------------------------ helpers --

def new_slide(bg, notes):
    s = prs.slides.add_slide(BLANK)
    _, rid = s.part.get_or_add_image_part(io.BytesIO(bg))
    xml = (f'<p:bg xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
           f'xmlns:a="{A}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
           f'<p:bgPr><a:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch>'
           f'</a:blipFill><a:effectLst/></p:bgPr></p:bg>')
    s._element.find(qn("p:cSld")).insert(0, etree.fromstring(xml))
    s.notes_slide.notes_text_frame.text = notes
    return s


def runs_xml(text, size, color=INK, bold=False, italic=False):
    """**bold** and `code` inline markup -> <a:r> elements."""
    out = []
    for tok in re.split(r"(\*\*.+?\*\*|`.+?`)", text):
        if not tok:
            continue
        b, font, t = bold, "Arial", tok
        if tok.startswith("**"):
            b, t = True, tok[2:-2]
        elif tok.startswith("`"):
            font, t = "Courier New", tok[1:-1]
        out.append(f'<a:r><a:rPr lang="en-US" sz="{int(size * 100)}" b="{int(b)}" i="{int(italic)}" dirty="0">'
                   f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill><a:latin typeface="{font}"/>'
                   f'<a:cs typeface="{font}"/></a:rPr><a:t>{escape(t)}</a:t></a:r>')
    return "".join(out)


def para_xml(item):
    """item: str (bullet), ('h', text) header, ('t', text) plain, ('s', text) sub-bullet, ('c', text) caption."""
    kind, text = ("b", item) if isinstance(item, str) else item
    if kind == "h":
        ppr = '<a:pPr algn="l"><a:spcBef><a:spcPts val="600"/></a:spcBef><a:spcAft><a:spcPts val="400"/></a:spcAft><a:buNone/></a:pPr>'
        return f"<a:p>{ppr}{runs_xml(text, 17, GREEN, bold=True)}</a:p>"
    if kind == "t":
        ppr = '<a:pPr algn="l"><a:spcAft><a:spcPts val="600"/></a:spcAft><a:buNone/></a:pPr>'
        return f"<a:p>{ppr}{runs_xml(text, 15)}</a:p>"
    if kind == "c":
        ppr = '<a:pPr algn="l"><a:buNone/></a:pPr>'
        return f"<a:p>{ppr}{runs_xml(text, 11, GRAY)}</a:p>"
    if kind == "p":  # plain, smaller
        ppr = '<a:pPr algn="l"><a:spcAft><a:spcPts val="400"/></a:spcAft><a:buNone/></a:pPr>'
        return f"<a:p>{ppr}{runs_xml(text, 13)}</a:p>"
    if kind == "m":  # bullet, smaller (dense slides)
        ppr = ('<a:pPr algn="l" marL="182880" indent="-182880"><a:spcAft><a:spcPts val="600"/></a:spcAft>'
               f'<a:buClr><a:srgbClr val="{GREEN}"/></a:buClr><a:buFont typeface="Arial"/><a:buChar char="•"/></a:pPr>')
        return f"<a:p>{ppr}{runs_xml(text, 13)}</a:p>"
    if kind == "s":
        ppr = ('<a:pPr algn="l" marL="502920" indent="-228600"><a:spcAft><a:spcPts val="300"/></a:spcAft>'
               f'<a:buClr><a:srgbClr val="{GREEN}"/></a:buClr><a:buFont typeface="Arial"/><a:buChar char="–"/></a:pPr>')
        return f"<a:p>{ppr}{runs_xml(text, 13)}</a:p>"
    ppr = ('<a:pPr algn="l" marL="246888" indent="-246888"><a:spcAft><a:spcPts val="700"/></a:spcAft>'
           f'<a:buClr><a:srgbClr val="{GREEN}"/></a:buClr><a:buFont typeface="Arial"/><a:buChar char="•"/></a:pPr>')
    return f"<a:p>{ppr}{runs_xml(text, 15)}</a:p>"


def text_box(slide, x, y, w, h, items, name="Text", anchor="t", raw_paras=None):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.name = name
    body = tb.text_frame._txBody
    for ch in list(body):
        body.remove(ch)
    paras = raw_paras if raw_paras is not None else "".join(para_xml(i) for i in items)
    xml = (f'<p:txBody xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="{A}">'
           f'<a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}"><a:noAutofit/></a:bodyPr>'
           f'<a:lstStyle/>{paras}</p:txBody>')
    for ch in etree.fromstring(xml):
        body.append(ch)
    return tb


def title(slide, text):
    text_box(slide, 0.6, 1.0, 12.13, 0.7, None, name="Title", anchor="ctr",
             raw_paras=f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml(text, 28, GREEN, bold=True)}</a:p>')


def slide_number(slide, n):
    xml = ('<a:p><a:pPr algn="r"/><a:fld id="{5C1D3A62-2C3B-4E0F-9A51-0F2D7B2E4A11}" type="slidenum">'
           f'<a:rPr lang="en-US" sz="1100"><a:solidFill><a:srgbClr val="{GRAY}"/></a:solidFill>'
           f'<a:latin typeface="Arial"/></a:rPr><a:t>{n}</a:t></a:fld></a:p>')
    text_box(slide, 12.13, 7.02, 0.6, 0.3, None, name="Slide Number", raw_paras=xml)


def picture(slide, file, x, y, w, h, alt, align="left"):
    """Fit the image inside the box (x, y, w, h), keeping its aspect ratio."""
    iw, ih = Image.open(IMG / file).size
    scale = min(w / iw, h / ih)
    pw, ph = iw * scale, ih * scale
    px = x + (w - pw) / 2 if align == "center" else x
    pic = slide.shapes.add_picture(str(IMG / file), Inches(px), Inches(y), Inches(pw), Inches(ph))
    pic._element.nvPicPr.cNvPr.set("descr", alt)
    return px, y, pw, ph


def table(slide, x, y, colw, rows, highlight=(), size=12, row_h=0.34, align_right_from=1, num_align="right"):
    gt = slide.shapes.add_table(len(rows), len(colw), Inches(x), Inches(y),
                                Inches(sum(colw)), Inches(row_h * len(rows)))
    tbl = gt.table
    tbl.first_row, tbl.horz_banding = True, False
    for c, wd in enumerate(colw):
        tbl.columns[c].width = Inches(wd)
    for r, row in enumerate(rows):
        tbl.rows[r].height = Inches(row_h)
        for c, val in enumerate(row):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.fill.solid()
            fill = GREEN if r == 0 else ROW_HI if r in highlight else (ROW_ALT if r % 2 == 0 else "FFFFFF")
            cell.fill.fore_color.rgb = RGBColor.from_string(fill)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = ""
            run = p.add_run()
            run.text = str(val)
            f = run.font
            f.name, f.size = "Arial", Pt(size)
            f.bold = r == 0 or r in highlight
            f.color.rgb = RGBColor.from_string("FFFFFF" if r == 0 else INK)
            from pptx.enum.text import PP_ALIGN
            from pptx.enum.text import MSO_ANCHOR
            num = PP_ALIGN.CENTER if num_align == "center" else PP_ALIGN.RIGHT
            p.alignment = num if c >= align_right_from else PP_ALIGN.LEFT
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    return gt


def set_cell(cell, text, fill, bold=False, color=INK, size=12, align="left"):
    cell.margin_left = cell.margin_right = Inches(0.08)
    cell.margin_top = cell.margin_bottom = Inches(0.03)
    cell.fill.solid()
    cell.fill.fore_color.rgb = RGBColor.from_string(fill)
    p = cell.text_frame.paragraphs[0]
    p.text = ""
    run = p.add_run()
    run.text = str(text)
    run.font.name, run.font.size, run.font.bold = "Arial", Pt(size), bold
    run.font.color.rgb = RGBColor.from_string(color)
    p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[align]
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE


def table_grouped(slide, x, y, colw, groups, sub, rows, highlight=(), size=12, row_h=0.36):
    """Two header rows: groups = [(label, span), ...] (first group spans both header rows), sub = second-row labels."""
    n = len(rows) + 2
    gt = slide.shapes.add_table(n, len(colw), Inches(x), Inches(y), Inches(sum(colw)), Inches(row_h * n))
    tbl = gt.table
    tbl.first_row, tbl.horz_banding = True, False
    for c, wd in enumerate(colw):
        tbl.columns[c].width = Inches(wd)
    for r in range(n):
        tbl.rows[r].height = Inches(row_h)
    c = 0
    for label, span in groups:
        set_cell(tbl.cell(0, c), label, GREEN, True, "FFFFFF", size, "left" if c == 0 else "center")
        for k in range(1, span):
            set_cell(tbl.cell(0, c + k), "", GREEN, True, "FFFFFF", size)
        if span > 1:
            tbl.cell(0, c).merge(tbl.cell(0, c + span - 1))
        c += span
    set_cell(tbl.cell(1, 0), "", GREEN, True, "FFFFFF", size)
    tbl.cell(0, 0).merge(tbl.cell(1, 0))
    for k, label in enumerate(sub):
        set_cell(tbl.cell(1, k + 1), label, "E6EEEA", True, INK, size, "center")
    for r, row in enumerate(rows):
        hi = r in highlight
        fill = ROW_HI if hi else (ROW_ALT if r % 2 else "FFFFFF")
        for c, val in enumerate(row):
            set_cell(tbl.cell(r + 2, c), val, fill, hi, INK, size, "left" if c == 0 else "center")
    return gt


def bar_chart(slide, x, y, w, h, data, colors=(GREEN, "A49665")):
    """Native horizontal clustered bar chart, categories top to bottom, values labelled."""
    gf = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(x), Inches(y), Inches(w), Inches(h), data)
    gf.name = "Results chart"
    ch = gf.chart
    ch.font.name, ch.font.size = "Arial", Pt(12)
    ch.font.color.rgb = RGBColor.from_string(INK)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.TOP
    ch.legend.include_in_layout = False
    ch.legend.font.size = Pt(12)
    cat = ch.category_axis
    cat.reverse_order = True
    cat.has_major_gridlines = False
    cat.tick_labels.font.size = Pt(12)
    cat.format.line.color.rgb = RGBColor.from_string("BFC5C9")
    val = ch.value_axis
    val.minimum_scale, val.maximum_scale = 0, 112
    val.has_major_gridlines = False
    val.visible = False
    plot = ch.plots[0]
    plot.gap_width, plot.overlap = 55, -8
    for ser, col in zip(plot.series, colors):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = RGBColor.from_string(col)
        ser.invert_if_negative = False
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.number_format, dl.number_format_is_linked = "0.0", False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    dl.font.size = Pt(11)
    dl.font.color.rgb = RGBColor.from_string(INK)
    return ch


def code_box(slide, x, y, w, h, lines, size=10.5):
    shp = slide.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))  # rectangle
    shp.name = "Label example"
    shp.fill.solid()
    shp.fill.fore_color.rgb = RGBColor.from_string("F2F4F3")
    shp.line.fill.background()
    shp.shadow.inherit = False
    paras = "".join(
        f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr><a:r><a:rPr lang="en-US" sz="{int(size * 100)}" dirty="0">'
        f'<a:solidFill><a:srgbClr val="{INK}"/></a:solidFill><a:latin typeface="Courier New"/>'
        f'<a:cs typeface="Courier New"/></a:rPr><a:t>{escape(l)}</a:t></a:r></a:p>' for l in lines)
    body = shp.text_frame._txBody
    for ch in list(body):
        body.remove(ch)
    xml = (f'<p:txBody xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="{A}">'
           f'<a:bodyPr wrap="square" lIns="109728" tIns="73152" rIns="109728" bIns="73152" anchor="t"><a:noAutofit/></a:bodyPr>'
           f'<a:lstStyle/>{paras}</p:txBody>')
    for ch in etree.fromstring(xml):
        body.append(ch)


def card(slide, x, y, w, h, items, name, anchor="ctr"):
    """Light-gray panel with text inside."""
    shp = slide.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.name = name
    shp.fill.solid()
    shp.fill.fore_color.rgb = RGBColor.from_string(ROW_ALT)
    shp.line.fill.background()
    shp.shadow.inherit = False
    text_box(slide, x + 0.25, y + 0.12, w - 0.5, h - 0.24, items, name=name + " text", anchor=anchor)


def flow_boxes(slide, x, y, labels, w=1.25, h=0.55, gap=0.42, size=12):
    """A row of rounded boxes joined by arrows (simple architecture sketch)."""
    for i, lab in enumerate(labels):
        bx = x + i * (w + gap)
        b = slide.shapes.add_shape(5, Inches(bx), Inches(y), Inches(w), Inches(h))  # rounded rectangle
        b.name = f"Layer {i + 1}"
        b.fill.solid()
        b.fill.fore_color.rgb = RGBColor.from_string("E6EEEA")
        b.line.color.rgb = RGBColor.from_string(GREEN)
        b.line.width = Pt(1.25)
        b.shadow.inherit = False
        tf = b.text_frame
        tf.margin_left = tf.margin_right = Inches(0.04)
        p = tf.paragraphs[0]
        from pptx.enum.text import PP_ALIGN
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = lab
        r.font.name, r.font.size, r.font.bold = "Arial", Pt(size), True
        r.font.color.rgb = RGBColor.from_string(INK)
        if i < len(labels) - 1:
            a = slide.shapes.add_shape(33, Inches(bx + w + 0.07), Inches(y + h / 2 - 0.1),
                                       Inches(gap - 0.14), Inches(0.2))  # right arrow
            a.name = f"Arrow {i + 1}"
            a.fill.solid()
            a.fill.fore_color.rgb = RGBColor.from_string("8A949C")
            a.line.fill.background()
            a.shadow.inherit = False


# ------------------------------------------------------------------- slides --
n = 0


def content(title_text, notes):
    global n
    n += 1
    s = new_slide(CONTENT_BG, notes)
    title(s, title_text)
    slide_number(s, n + 1)
    return s


# 1. Title -----------------------------------------------------------------
s = new_slide(TITLE_BG, "Title (about 20 seconds). One sentence: ScreenSense remembers "
              "only the windows you approve, and when an error appears it finds the earlier screenshot that shows "
              "the line that caused it and highlights that line.")
text_box(s, 3.2, 1.75, 9.5, 1.7, None, name="Title", anchor="b", raw_paras=(
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("ScreenSense: Localizing the Visual Cause", 32, GREEN, True)}</a:p>'
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("of Software Errors in Screen History", 32, GREEN, True)}</a:p>'))
text_box(s, 3.2, 3.85, 9.5, 0.35, [("t", "Rishitha Adapa, Jiaxiang Zhang, Lakshmi Deepak Chidagam")], name="Authors")
text_box(s, 3.2, 4.3, 9.5, 0.6, None, name="Venue", raw_paras=(
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("Group 4 · ITCS 6169/8169 Computer Vision · Final Project Presentation, Fall 2026", 13, GRAY)}</a:p>'
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("University of North Carolina at Charlotte", 13, GRAY)}</a:p>'))
text_box(s, 3.2, 5.2, 9.5, 0.8, None, name="Tagline", raw_paras=(
    f'<a:p><a:pPr algn="l"><a:spcAft><a:spcPts val="400"/></a:spcAft><a:buNone/></a:pPr>{runs_xml("Which earlier screenshot caused the error on screen now, and which line?", 18)}</a:p>'
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("Fine-tuned Qwen2.5-VL-3B: 100% top-1 on our benchmark, 94.5% on real VS Code screenshots", 16, GREEN, bold=True)}</a:p>'))

# 2. Intro: the dashcam idea -------------------------------------------------
s = content("Have You Ever Had This Happen?",
            "Opening hook (about 1 minute). Ask the room: who has run a program, seen it fail, and then spent minutes "
            "looking for the line they mistyped earlier? The error shows where the program stopped, not where the "
            "mistake was made. Our idea is a dashcam for the screen: it records all the time, but only the windows you "
            "approve, and when something goes wrong it rewinds to the moment that matters. The next slide shows a "
            "concrete example.")
text_box(s, 0.6, 1.95, 7.0, 2.4, [
    ("h", "A familiar moment"),
    "You edit a config file, read the docs, check `ls` … and ten minutes later the program fails",
    "The error shows **where the program stopped**, not **where you made the mistake**",
    "So you scroll back, reopen files and try to remember what you typed",
], name="Hook")
text_box(s, 0.6, 4.35, 7.0, 0.45, [("h", "Our idea: a dashcam for your screen")], name="Idea header")
table(s, 0.6, 4.85, [1.3, 2.6, 3.1], [
    ["", "Dashcam", "ScreenSense"],
    ["Records", "The road, all the time", "Only the windows you approve"],
    ["Event", "An accident", "An error message"],
    ["Rewind", "To the seconds before it", "To the frame with the causing line"],
], size=13, row_h=0.4, align_right_from=99)
px, py, pw, ph = picture(s, "dashcam_user.jpg", 7.95, 2.25, 4.78, 3.9, "A dashcam mounted on a windshield; its "
                         "screen shows the road ahead that it is recording.", "center")
text_box(s, px, py + ph + 0.1, pw, 0.4, [("c", "A dashcam records all the time, so you can rewind after an "
                                         "incident.")], name="Caption")

# 3. Problem -----------------------------------------------------------------
s = content("Problem: The Error You See Is Not the Mistake You Made",
            "Problem and motivation (about 1.5 minutes with the next slide). Walk the timeline left to right: the "
            "typo is typed in config.py, the README and ls show the correct name, then the program fails. A colleague "
            "who watched the screen could point back to panel (a); ScreenSense should do the same.")
_, _, _, ph = picture(s, "teaser.png", 0.6, 1.9, 12.13, 3.1, "Timeline of four windows: config.py with the misspelled "
                      "file studnets.csv 21 seconds earlier, a README and a directory listing with the correct name, "
                      "and the FileNotFoundError now; an arrow points from the error back to the config line.", "center")
text_box(s, 0.6, 1.9 + ph + 0.08, 12.13, 0.25, [("c", "Schematic of a recorded screen history: the cause (a) was on "
                                                       "screen 21 s before the error (d); (b) and (c) are look-alike distractors.")], name="Caption")
text_box(s, 0.6, 5.55, 12.13, 1.3, [
    "**The mistake comes first:** a typo typed minutes earlier surfaces later, as an error in another window",
    "**Assistants see only the current screen:** the user has to remember, find and paste the context",
    "**Our goal:** from the visible error alone, retrieve the earlier frame that shows the causing line, and highlight that line",
], name="Bullets")

# 4. Challenges ----------------------------------------------------------------
s = content("Why Is This Hard?",
            "Four reasons this is not plain text search. Read the bold line, then the example under it. The third one "
            "is the key point: the error message and its cause can share no words at all.")
CW, CH = 5.92, 2.3
for i, (head, desc, eg) in enumerate([
    ("One character decides", "The mistake can be a single wrong letter in rendered code",
     "**e.g.** `studnets.csv` vs. `students.csv`"),
    ("Look-alike distractors", "Other windows show the same names, often spelled correctly",
     "**e.g.** the README and `ls` both list `students.csv`"),
    ("Cause and error may share no words", "Matching words between the error and the screen is not enough",
     "**e.g.** `EPOCHS = \"10\"` → “'str' object cannot be interpreted as an integer”"),
    ("Privacy", "The screen history must stay with the user",
     "**e.g.** record only approved windows; nothing leaves the computer without consent"),
]):
    card(s, 0.6 + (i % 2) * (CW + 0.29), 1.95 + (i // 2) * (CH + 0.3), CW, CH,
         [("h", head), ("t", desc), ("t", eg)], name=f"Challenge {i + 1}")

# 5. Task: input, output, evaluation -------------------------------------------------
s = content("Task: Input, Output and Evaluation",
            "Problem statement. Input: the recorded screenshots, the last of which shows the error; the error text read "
            "by OCR is the query. Output: a ranking of the earlier screenshots and a box on the causing line in the top "
            "one. Evaluation on the test episodes: Top-1 checks the screenshot, Loc@0.5 also checks the box, and "
            "precision/recall/F1 check every earlier screenshot. Loc@0.5 is the strict metric because it is what the "
            "user actually sees.")
flow_boxes(s, 0.6, 1.95, ["Input", "Output", "Evaluation"], w=3.6, h=0.55, gap=0.66, size=16)
for i, items in enumerate([
    ["Screenshots of approved windows, one per second: F1 … FT",
     "The last one, FT, shows the error",
     "The error text, read from FT by OCR, is the query"],
    ["A ranking of the earlier screenshots F1 … FT−1, most likely cause first",
     "A box around the causing line in the top-ranked screenshot"],
    ["**Top-1:** the top-ranked screenshot shows the causing line",
     "**Loc@0.5:** Top-1 is right and the box overlaps the true line (IoU ≥ 0.5)",
     "**Precision / recall / F1:** every earlier screenshot labelled cause or not"],
]):
    text_box(s, 0.6 + i * 4.26, 2.8, 3.6, 3.2, items, name=["Input", "Output", "Evaluation"][i] + " text")
text_box(s, 0.6, 5.45, 12.13, 1.4, [
    ("t", "**Example (slide 3):** input = the four screenshots (a)–(d)"),
    ("t", "Correct output = screenshot (a) ranked first, with a box on `DATA_FILE = \"studnets.csv\"`"),
    ("c", "IoU = overlap area ÷ union area of the predicted and true boxes. Methods see only pixels and OCR text: "
          "no source code, no running the program."),
], name="Example")

# 5. Dataset 1 -----------------------------------------------------------------
s = content("Dataset 1: ScreenSense-Bench (Built by Us)",
            "Dataset (about 2 minutes with the next slide). We generated the data ourselves: no public dataset links "
            "screen recordings to the earlier cause of an error, and recording real developers' screens is exactly "
            "the privacy problem the app avoids. The label box is [x, y, width, height] in pixels.")
_, _, _, ph = picture(s, "fig_dataset.png", 0.6, 1.9, 6.4, 2.6, "Top: one episode as a strip of seven frames, with the "
                      "frame showing the causing line in green and the error frame in red. Bottom: four labelled "
                      "causing lines in different themes, fonts and scales.")
text_box(s, 0.6, 1.9 + ph + 0.06, 6.4, 0.25, [("c", "(a) One episode: green = frames showing the causing line, red = error. (b) Labelled lines.")], name="Caption")
code_box(s, 0.6, 4.95, 6.4, 1.6, [
    '"error_type": "missing_file",',
    '"cause_line_text": "DATASET_FILE = \\"salis_2024.csv\\"",',
    '"frames": [ ...',
    '  {"file": "frame_000003.png", "is_cause": true,',
    '   "cause_bbox": [124, 181, 589, 28]},',
    '  {"file": "frame_000004.png", "is_cause": false,',
    '   "cause_bbox": null}, ... ]',
])
text_box(s, 7.45, 1.95, 5.28, 4.9, [
    ("h", "Source"),
    "Rendered programmatically: no public dataset pairs screen recordings with error causes",
    "Same format the app records: PNG frames + metadata.json",
    ("h", "Size and splits"),
    "320 episodes, 2,028 frames, 8 Python / Node.js error types",
    "40 episodes per type → 200 / 48 / 72 train / val / test",
    ("h", "Labels (example on the left)"),
    "Per frame: is the causing line visible, and its pixel box",
    "Hard negatives: `ls`, READMEs and helper files show the correct name",
    "4 editor + 3 terminal themes, 5 fonts, 1× and 2× scale",
], name="Bullets")

# 6. Dataset 2 -----------------------------------------------------------------
s = content("Dataset 2: Real VS Code Screenshots (CodeSCAN, Public)",
            "Our own test split comes from the same generator as training, so a fine-tuned model can saturate it. "
            "CodeSCAN gives real IDE rendering. Per episode one visible line of a real screenshot is the cause, the "
            "matching error is rendered as the query, and other files of the same repository are distractors.")
_, _, _, ph = picture(s, "ood_example.png", 0.6, 1.9, 6.4, 4.2, "A real VS Code screenshot of a matplotlib script; line "
                      "28, ax.spines['right'].set_color('none'), is boxed in green (label) and blue (prediction).")
text_box(s, 0.6, 1.9 + ph + 0.06, 6.4, 0.45, [("c", "Query: KeyError: 'right'. Green = CodeSCAN line box (label), "
                                                      "blue = box from our fine-tuned VLM.")], name="Caption")
text_box(s, 7.45, 1.95, 5.28, 4.9, [
    ("h", "Source"),
    "CodeSCAN (Naumann et al., VISAPP 2025): 12,000 real VS Code screenshots",
    "About 100 themes, 25 fonts, varied layouts; pixel-exact line boxes; academic use",
    ("h", "Our test set (test only, no retraining)"),
    "275 episodes, 127 repositories, 1,288 candidate frames, 6 error types",
    "**Cause:** one visible line (import, file path, dict key, assignment, Node `require`)",
    "**Query:** the matching Python / Node.js error, shown in a terminal",
    "**Distractors:** other files of the same repository",
], name="Bullets")

# 7. System -------------------------------------------------------------------
s = content("Method: ScreenSense System Architecture",
            "Methodology (about 3 minutes for this and the next two slides). The top row runs continuously at one "
            "frame per second, only for approved windows. The bottom row runs when an error appears. The scoring "
            "block in the middle is where the compared methods differ.")
_, _, _, ph = picture(s, "system.png", 0.6, 1.85, 12.13, 3.45, "Architecture. Recording row: approval, consent gate, "
                      "capture (WGC on Windows, Quartz on macOS), keyframes, OCR index, memory. Query row: live error, "
                      "query, scoring of every candidate by rules, line reranker or VLM, rank and ground, evidence.", "center")
text_box(s, 0.6, 1.85 + ph + 0.25, 5.9, 1.4, [
    "**Consent gate:** window id, PID and process start time re-checked on every frame; recording stops if any changes",
    "**Two platforms:** one platform layer; we added the macOS backend (Quartz capture, `libproc` identity)",
], name="Left bullets")
text_box(s, 6.83, 1.85 + ph + 0.25, 5.9, 1.4, [
    "**Local memory:** 1 fps PNG frames, SSIM de-duplication, Tesseract OCR merged into text rows",
    "**Query time:** score every earlier frame, return the best frame with the causing line boxed",
], name="Right bullets")

# 7b. Two steps: find, then explain -------------------------------------------------
s = content("How ScreenSense Helps: Find, Then Explain",
            "Two steps. Step 1 finds where the mistake is: given the error and the recorded history, it returns the "
            "earlier screenshot and highlights the causing line, on the user's computer. The original app does this "
            "with hand-written regular expressions that pull a missing file or module name out of the error; this "
            "project replaces them with learned models and measures them. Step 2 is optional: after the user clicks "
            "AI analysis and agrees in a consent dialog, the found screenshot and its OCR text are sent to a cloud "
            "model, Claude Opus 5.5 through the Claude API or gpt-5-mini through the OpenAI API, whichever key is "
            "set. It explains the error and how to fix it; the demo video shows its answers. Step 2 is the same "
            "whichever Step 1 method is used, and we did not evaluate it.")
flow_boxes(s, 0.6, 1.95, ["Step 1: Find where", "Step 2: Explain how to fix"], w=5.6, h=0.6, gap=0.93, size=16)
text_box(s, 0.6, 2.8, 5.6, 3.3, [
    "**Input:** the error on screen + the recorded screen history",
    "**Output:** the earlier screenshot, with the causing line highlighted",
    "Runs on the user's computer, no network",
    "**Original app:** hand-written text rules (regular expressions)",
    ("s", "e.g. from “No module named 'numpy'” take `numpy`, then find a line containing it"),
    "**This project:** learned models instead of the rules; the 4-bit 2B model runs on the laptop",
], name="Step 1")
text_box(s, 7.13, 2.8, 5.6, 3.3, [
    "**Optional:** only if the user clicks “AI analysis” and agrees",
    "Sends the found screenshot and its text to Claude (Claude Opus 5.5) or OpenAI (gpt-5-mini)",
    "**Output:** why the error happened and how to fix it; the user can ask follow-up questions",
    "The same for every Step 1 method; not part of our evaluation",
], name="Step 2")
card(s, 0.6, 6.15, 12.13, 0.65, [("t", "**This project improves and measures Step 1.** Often the highlighted line "
                                       "is already enough: `studnets` → `students`.")], name="Scope")

# Results files read by slides 12-15 ---------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
OD = json.loads((ROOT / "benchmark_runs" / "results_ondevice.json").read_text())
OOD_DIR = ROOT / "benchmark_runs_ood" / "codescan"
OOD_DIAG = json.loads((OOD_DIR / "diagnostics_ood.json").read_text())
OOD_LORA = json.loads((OOD_DIR / "results_ood.json").read_text())["vlm_lora"]
TAGS = ("qwen25vl3b", "qwen3vl2b", "smolvlm500m", "smolvlm256m")
MAKER = {"qwen25vl3b": "Alibaba (Qwen)", "qwen3vl2b": "Alibaba (Qwen)",
         "smolvlm500m": "Hugging Face", "smolvlm256m": "Hugging Face"}


def od(tag, key):
    r = OD[tag].get(key)
    return f"{r['top1']:.1f} / {r['loc']:.1f}" if r else "–"


def odt(tag, key, fmt):
    v = (OD[tag].get("device") or {}).get(key)
    return format(v, fmt) if v is not None else "–"


def train_minutes(tag):
    log = (ROOT / "benchmark_runs" / "vlm_lora" / "train_log.json" if tag == "qwen25vl3b" else
           ROOT / "benchmark_runs" / "vlm_lora_adapters_info" / f"train_log_{tag}.json")
    return round(json.loads(log.read_text())["log"][-1]["elapsed_s"] / 60)


MINUTES = [train_minutes(t) for t in TAGS]


# 10. Methods -----------------------------------------------------------------------
s = content("Methods We Compare",
            "Methods (about 1.5 minutes). Two baselines without training: the original app's rules and BM25 text "
            "search. Our two learned methods: a small network that scores every OCR text line with 20 simple clues "
            "(shared name, likely typo, line type, time before the error), and Qwen-VL fine-tuned with LoRA, which looks "
            "at the screenshot image itself. For Qwen we ask one yes/no question per earlier screenshot; the score is "
            "how much more it leans to yes than no, and the box is the OCR row that matches the line it copies. "
            "Untrained, Qwen corrects the typo while copying, so the box misses; LoRA fixes that. LoRA trains small "
            "rank-16 add-on weights; the base model stays frozen. Reranker details and its ablation are in the report.")
table(s, 0.6, 1.95, [2.35, 3.75, 1.1], [
    ["Method", "How it scores a screenshot", "Trained?"],
    ["Rules (original app)", "Text templates on OCR: “No module named 'X'” → find a line with X", "No"],
    ["BM25 (text search)", "Counts words the OCR text shares with the error", "No"],
    ["Line reranker (ours)", "Small network over 20 clues per OCR line: shared name, likely typo, line type, time",
     "Yes (CPU)"],
    ["Qwen-VL + LoRA (ours)", "Looks at the screenshot image: is the cause here?", "Yes (GPU)"],
], highlight=(4,), size=12, row_h=0.6, align_right_from=99)
text_box(s, 0.6, 5.25, 7.2, 1.6, [
    ("m", "**Box:** every method highlights the OCR text row of the line it picks"),
    ("m", "**Rules** have templates for only 3 of 8 error types: missing file, missing module, Node require"),
    ("m", "**Why small models:** the screen history stays on the user's computer, so we also test 2B, 0.5B "
          "and 0.26B models on a laptop (slide 13)"),
], name="Notes on methods")
text_box(s, 8.2, 1.95, 4.53, 0.4, [("h", "How Qwen scores a screenshot")], name="Qwen header")
code_box(s, 8.2, 2.45, 4.53, 1.4, [
    "Q: Does this screenshot show the",
    "   line that caused this error?",
    "   Answer yes or no, then copy it.",
    "A: yes",
    '   DATA_FILE = "studnets.csv"',
], size=12)
text_box(s, 8.2, 4.0, 4.53, 2.85, [
    ("m", "**Score:** how much more it leans to “yes” than “no”"),
    ("m", "**Box:** the OCR row that matches the copied line"),
    ("m", "**Why fine-tune:** untrained, Qwen “fixes” the typo (`inventtory` → `inventory`), so the box misses"),
    ("m", "**LoRA:** base model frozen, small add-on weights, 951 training examples"),
], name="Qwen details")

# 11. Results: training vs. test ----------------------------------------------------
s = content("Results on Our Test Set: Training vs. Test",
            "Results (about 1.5 minutes). The course asks for training and test numbers. Train = the 200 episodes the "
            "models learned from; test = 72 episodes they never saw. Right screenshot is Top-1; right line is Loc@0.5, "
            "the box the user actually sees. Qwen with LoRA is best: 100% and 90.3% on test. Train and test are close "
            "for every method, so there is no sign of memorizing. The rules almost never answer: they have templates "
            "for only three error types, and OCR turns the straight quotes they need into curly ones or drops them. "
            "BM25 is fooled by look-alike windows such as the README and ls output. Caveat: these episodes come from "
            "the same generator as the training data, so the next slide tests real screenshots. Per-error-type "
            "results are in the report.")
table_grouped(s, 0.6, 1.9, [3.13] + [1.125] * 8,
              [("Method", 1), ("Right screenshot", 2), ("Right line", 2), ("Precision", 2), ("Recall", 2)],
              ["Train", "Test"] * 4, [
                  ["Rules (original app)", "15.0", "13.9", "15.0", "13.9", "100", "100", "16.1", "14.7"],
                  ["BM25 (text search)", "42.5", "43.1", "15.0", "13.9", "49.9", "51.9", "58.4", "50.5"],
                  ["Line reranker (ours)", "96.5", "94.4", "92.0", "79.2", "92.0", "87.7", "92.9", "85.3"],
                  ["Qwen, untrained", "85.0", "84.7", "68.5", "63.9", "67.3", "66.2", "91.6", "89.9"],
                  ["Qwen + LoRA (ours)", "100", "100", "96.0", "90.3", "99.0", "97.3", "100", "100"],
              ], highlight=(4,), size=12, row_h=0.34)
text_box(s, 0.6, 4.5, 5.9, 2.4, [
    ("h", "How to read it"),
    ("m", "**Right screenshot:** the top-ranked screenshot shows the causing line (Top-1)"),
    ("m", "**Right line:** and its box overlaps the true line by at least half (Loc@0.5)"),
    ("m", "**Precision / recall:** every earlier screenshot marked as cause or not"),
    ("c", "Qwen = Qwen2.5-VL-3B. Train: 200 episodes, test: 72 unseen episodes. All numbers in %."),
], name="How to read")
text_box(s, 6.83, 4.5, 5.9, 2.4, [
    ("h", "What it shows"),
    ("m", "**Qwen + LoRA is best:** 100% right screenshot, 90.3% right line"),
    ("m", "**Train ≈ test** for every method: no sign of memorizing"),
    ("m", "**Rules:** templates for 3 of 8 error types, and OCR breaks the quotes they match on"),
    ("m", "**BM25:** fooled by look-alike windows (README, `ls`)"),
    ("c", "Caveat: same generator as the training data. Slide 12 tests real screenshots."),
], name="What it shows")

# 12. Real screenshots ---------------------------------------------------------------
s = content("Real VS Code Screenshots: Does It Generalize?",
            "Real screenshots (about 1.5 minutes). CodeSCAN is a public set of real VS Code screenshots. None of them "
            "was used for training. The fine-tuned Qwen still picks the right screenshot 94.5% of the time. The line "
            "reranker collapses from 94.4 to 34.5, below BM25, because its hand-made clues fit our own generator. "
            "But the right-line score drops to 29.1%: the box comes from OCR, and OCR finds the causing line as a "
            "text row in only 38.5% of real screenshots versus 95.8% of ours. Slide 14 shows where the box is lost.")
table(s, 0.6, 1.95, [2.75, 1.3, 1.2, 1.2, 1.0], [
    ["Method", "Our test top-1", "Real top-1", "Real Loc@.5", "Real F1"],
    ["Rules (original app)", "13.9", "16.0", "11.3", "25.5"],
    ["BM25 (text search)", "43.1", "67.6", "12.4", "50.6"],
    ["Line reranker (ours)", "94.4", "34.5", "8.7", "39.1"],
    ["Qwen, untrained", "84.7", "81.8", "17.5", "35.3"],
    ["Qwen + LoRA (ours)", "100.0", "94.5", "29.1", "74.5"],
], highlight=(5,), size=12, row_h=0.4)
text_box(s, 0.6, 4.45, 7.45, 0.5, [("c", f"{round(OOD_DIAG['lora_correct_top1'] / OOD_LORA['top1'] * 100)} episodes "
                                         "built from real CodeSCAN screenshots (1,288 candidate frames); Qwen = "
                                         "Qwen2.5-VL-3B; no retraining; thresholds from our validation split. In %.")],
         name="Caption")
card(s, 0.6, 5.2, 7.45, 1.1, [("t", "**Finding the screenshot transfers to real screens (94.5%). Drawing the box "
                                    "does not (29.1%): the box comes from OCR.**")], name="Takeaway")
text_box(s, 8.4, 1.95, 4.33, 4.9, [
    ("h", "Observations"),
    ("m", "**Qwen + LoRA transfers:** right screenshot in 94.5% of real episodes (untrained: 81.8%)"),
    ("m", "**Line reranker does not:** 94.4 → 34.5, below BM25; its hand-made clues fit our generator"),
    ("m", "**Boxes fail:** OCR finds the causing line as a row in only 38.5% of real screenshots (ours: 95.8%)"),
    ("m", "These real screenshots were never used for training"),
], name="Observations")

# 13. Small models on the laptop -------------------------------------------------------
s = content("Small Models on a Laptop: Train on the Server, Test on the Mac",
            "Laptop (about 1.5 minutes). Read the three boxes first: all four models are trained on the university "
            "GPU server with the same 951 training examples and the same LoRA recipe; each fine-tuned model is "
            "merged and compressed to 4-bit weights with MLX; then it runs on Jiaxiang's 8 GB M2 MacBook. All four do "
            "the same job as Qwen on slide 10. Qwen3-VL-2B is as accurate as the 3B model at about half the size. "
            "The SmolVLM models below 1B parameters fall to near random on real screenshots. The image part of each "
            "screenshot does not depend on the error, so the app can compute it while recording; then about five "
            "seconds pass from the error to the highlighted line. Real screenshots were tested on the server only.")
flow_boxes(s, 0.6, 1.95, ["1. Train on the GPU server",
                          "2. Merge + compress to 4-bit",
                          "3. Test on an 8 GB MacBook"], w=3.6, h=0.6, gap=0.665, size=14)
text_box(s, 0.6, 2.72, 12.13, 0.6, [
    ("p", f"**Server:** cci-abc, 8× NVIDIA Quadro RTX 5000. All four models: same 951 training examples, same "
          f"LoRA recipe, {min(MINUTES)}–{max(MINUTES)} min each."),
    ("p", "**Mac:** Apple M2, MLX, our 72-episode test. Real screenshots: tested on the server only."),
], name="Setup")
table(s, 0.6, 3.45, [2.0, 1.5, 0.95, 1.05, 1.55, 1.75, 1.45, 1.88], [
    ["Model", "Made by", "Params", "4-bit size", "Our test: GPU", "Our test: Mac 4-bit", "Real: GPU",
     "s / screenshot (Mac)"],
    *[[OD[t]["title"], MAKER[t], f"{OD[t]['params_b']:.2f} B", odt(t, "disk_gb", ".1f") + " GB",
       od(t, "server_test"), od(t, "device_test"), od(t, "server_ood"), odt(t, "median_frame_s", ".1f")]
      for t in TAGS],
], highlight=(2,), size=12, row_h=0.4, align_right_from=2, num_align="center")
text_box(s, 0.6, 5.6, 12.13, 0.3, [("c", "Each cell: right screenshot / right line (%). GPU = uncompressed, on the "
                                         "server. –: not reported, because SmolVLM's MLX version does not match its GPU "
                                         "scores.")], name="Caption")
text_box(s, 0.6, 6.0, 5.9, 0.9, [
    ("m", f"**Qwen3-VL-2B is the pick:** as accurate as the 3B at {odt('qwen3vl2b', 'disk_gb', '.1f')} GB "
          f"({odt('qwen3vl2b', 'peak_memory_gb', '.1f')} GB peak memory)"),
    ("m", "**4-bit keeps the accuracy:** Mac ≈ GPU"),
], name="Left bullets")
text_box(s, 6.83, 6.0, 5.9, 0.9, [
    ("m", "**Below 1B fails:** SmolVLM is near random on real screenshots"),
    ("m", f"**About {odt('qwen3vl2b', 'mean_cascade_cached_s', '.0f')} s per error on the Mac:** image part "
          "computed while recording, only the top-3 screenshots scored"),
], name="Right bullets")

# 14. Limitations --------------------------------------------------------------------
n_ood = round(OOD_DIAG["lora_correct_top1"] / OOD_LORA["top1"] * 100)
n_bound = round(OOD_DIAG["lora_loc_upper_bound"] * n_ood / 100)
n_loc = round(OOD_LORA["loc"] * n_ood / 100)
s = content("Limitations",
            "Limitations (about 1 minute). Left: on real screenshots, follow the 275 episodes down. Qwen picks the "
            "right screenshot in 260. But the box is the OCR row that matches the copied line, and OCR has that line "
            "as a proper row in only 103 of them; in 80 the box lands on the line. So the model is not the "
            "bottleneck, OCR is. Right: what our results do not show yet. All training data is synthetic. On the Mac "
            "we ran only our 72-episode test, not the real screenshots, and the Mac runs reuse the OCR computed on "
            "the server. Models below 1B do not work, and the MLX port of SmolVLM does not match its GPU scores. The "
            "desktop app still uses the rules, and we did not evaluate Step 2, the API explanation.")
text_box(s, 0.6, 1.95, 6.0, 0.4, [("h", "Where the box is lost on real screenshots")], name="Chart header")
cd = CategoryChartData()
cd.categories = [f"All real episodes ({n_ood})", f"Right screenshot ({OOD_DIAG['lora_correct_top1']})",
                 f"…and OCR found that line ({n_bound})", f"…and the box is on it ({n_loc})"]
cd.add_series("% of real episodes", (100.0, OOD_LORA["top1"], OOD_DIAG["lora_loc_upper_bound"], OOD_LORA["loc"]))
ch = bar_chart(s, 0.45, 2.4, 6.15, 3.55, cd, colors=(GREEN,))
ch.has_legend = False
ch.has_title = False
ch.plots[0].gap_width = 45
ch.plots[0].data_labels.number_format = '0.0"%"'
last = ch.plots[0].series[0].points[3].format.fill
last.solid()
last.fore_color.rgb = RGBColor.from_string("A49665")
text_box(s, 0.6, 6.05, 6.0, 0.8, [("c", "Qwen2.5-VL-3B + LoRA on the real CodeSCAN screenshots; % of all episodes. "
                                        "The box is the OCR row that matches the copied line (slide 10).")],
         name="Chart caption")
text_box(s, 6.95, 1.95, 5.78, 4.9, [
    ("h", "What our results do not show yet"),
    ("m", "**Boxes depend on OCR:** it finds the causing line as a row in 95.8% of our screenshots but only "
          "38.5% of real ones"),
    ("m", "**Synthetic training data:** every training example comes from our generator; our own test set is "
          "saturated (100%)"),
    ("m", "**Laptop tests are partial:** the 4-bit models ran only on our 72-episode test; real screenshots were "
          "scored on the server, and the Mac runs reuse OCR computed there"),
    ("m", "**Below 1B fails:** SmolVLM is near random on real screenshots; its MLX port does not match its GPU "
          "scores"),
    ("m", "**Not in the app yet:** the desktop app still uses the rules; Step 2 (the API explanation) is not "
          "evaluated"),
], name="Limitations")

# 15. Conclusion -------------------------------------------------------------------------
s = content("Conclusion and Lessons Learned",
            "Conclusion (about 1 minute). Thirty-second summary from the left column, then the lessons learned. "
            "Adjust the lessons to your own experience.")
text_box(s, 0.6, 1.95, 6.1, 4.9, [
    ("h", "Summary"),
    "Defined visual causal error localization: find the earlier frame and line that caused an error",
    "Extended ScreenSense to macOS with consent-bound, per-window capture",
    "Built ScreenSense-Bench (320 episodes) and a 275-episode real-screenshot test",
    "Rules 13.9% → reranker 94.4% → Qwen2.5-VL-3B + LoRA 100% top-1 (94.5% on real screenshots)",
    f"Trained on a GPU server, tested on an 8 GB MacBook: Qwen3-VL-2B in 4-bit "
    f"({odt('qwen3vl2b', 'disk_gb', '.1f')} GB) scores {od('qwen3vl2b', 'device_test')} on our test",
], name="Summary")
text_box(s, 7.1, 1.95, 5.63, 4.9, [
    ("h", "Lessons learned"),
    "Exact labels (line boxes) took more work than the models",
    "OCR, not the model, limits what the user sees on real screens",
    "A saturated benchmark is a warning sign; test on a different source",
    ("h", "Next steps"),
    "Boxes predicted by the VLM instead of OCR rows",
    "A small set of consented real recordings with labels",
    "Integrate the fine-tuned model into the desktop app",
], name="Lessons")

# 16. Team (not counted) --------------------------------------------------
s = content("Team and Contributions",
            "Replace each [contribution] with what that person actually did. Mention that Checkpoints 1-2 built the "
            "Windows app, and the final phase added the macOS port, the benchmark, the learned models and the evaluation.")
text_box(s, 0.6, 1.95, 5.8, 4.6, [
    ("h", "Group 4"),
    "**Rishitha Adapa:** [contribution]",
    "**Jiaxiang Zhang:** [contribution]",
    "**Lakshmi Deepak Chidagam:** [contribution]",
], name="Members")
text_box(s, 7.0, 1.95, 5.73, 4.8, [
    ("h", "Checkpoints 1–2: the Windows app"),
    "Window discovery and per-session approval, Windows Graphics Capture",
    "Continuous recording, history and MP4 export",
    "Keyframe selection, OCR and rule-based error retrieval",
    ("h", "Final phase: research and evaluation"),
    "macOS port behind a shared platform layer",
    "ScreenSense-Bench: 320 labelled episodes",
    "Learned line reranker and Qwen2.5-VL-3B with LoRA",
    "Real-screenshot test (CodeSCAN) and CVPR-style report",
    "Smaller models in 4-bit, tested on an 8 GB MacBook",
], name="Work")

# 17. Q&A -------------------------------------------------------------------------------
s = new_slide(TITLE_BG, "Likely questions. Why synthetic data? Exact line labels and no recording of real people's "
              "screens; CodeSCAN checks real rendering. Is 100% top-1 overfitting? In-distribution; on real screenshots "
              "it is 94.5%. Why not a cloud model? Screen history should stay on the device: Qwen3-VL-2B in 4-bit runs on an "
              "8 GB MacBook with the same accuracy, and models below 1B fail on real screenshots. Why "
              "is Loc low on real screens? The box comes from Tesseract, which finds the line in only 38.5% of them. "
              "Where did what run? Training, merging and 4-bit conversion on the university GPU server (cci-abc); the "
              "4-bit models were tested on an 8 GB M2 MacBook on our 72-episode test; the real screenshots were "
              "tested on the server only.")
text_box(s, 3.2, 2.3, 9.5, 1.0, None, name="Title", anchor="b", raw_paras=(
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("Thank You · Questions?", 36, GREEN, True)}</a:p>'))
text_box(s, 3.2, 3.6, 9.5, 1.2, None, name="Details", raw_paras=(
    f'<a:p><a:pPr algn="l"><a:spcAft><a:spcPts val="600"/></a:spcAft><a:buNone/></a:pPr>{runs_xml("Group 4: Rishitha Adapa, Jiaxiang Zhang, Lakshmi Deepak Chidagam", 16)}</a:p>'
    f'<a:p><a:pPr algn="l"><a:spcAft><a:spcPts val="300"/></a:spcAft><a:buNone/></a:pPr>{runs_xml("Code, report and slides: github.com/JiaxiangCxx/Multimodal-Screen-Context-Assistant", 13, GRAY)}</a:p>'
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("Demo (video + interactive): jiaxiangcxx.github.io/Multimodal-Screen-Context-Assistant", 13, GRAY)}</a:p>'))

prs.save(str(OUT))
print("saved", OUT, "slides:", len(prs.slides))
