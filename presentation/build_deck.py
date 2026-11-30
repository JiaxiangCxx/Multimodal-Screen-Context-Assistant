"""Build the ScreenSense final presentation on the UNC Charlotte template (GLPilot_UNCC.pptx).

Keeps the template's masters, theme and background images; replaces all slides.

Note: the final ScreenSense_Final_Presentation.pptx was afterwards edited by hand in PowerPoint (layout, wording,
font sizes), so this script no longer reproduces it exactly; the PPTX is the final version. Speaker notes come
from script.md.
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

GREEN, INK, GRAY, RED = "005035", "101820", "5B6670", "C8102E"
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
    """**bold**, `code` and !!red!! inline markup -> <a:r> elements."""
    out = []
    for tok in re.split(r"(\*\*.+?\*\*|`.+?`|!!.+?!!)", text):
        if not tok:
            continue
        b, font, t, c = bold, "Arial", tok, color
        if tok.startswith("**"):
            b, t = True, tok[2:-2]
        elif tok.startswith("`"):
            font, t = "Courier New", tok[1:-1]
        elif tok.startswith("!!"):
            t, c = tok[2:-2], RED
        out.append(f'<a:r><a:rPr lang="en-US" sz="{int(size * 100)}" b="{int(b)}" i="{int(italic)}" dirty="0">'
                   f'<a:solidFill><a:srgbClr val="{c}"/></a:solidFill><a:latin typeface="{font}"/>'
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
    if kind == "n":  # numbered step under a bullet: indented, no bullet character
        ppr = '<a:pPr algn="l" marL="502920" indent="0"><a:spcAft><a:spcPts val="400"/></a:spcAft><a:buNone/></a:pPr>'
        return f"<a:p>{ppr}{runs_xml(text, 15)}</a:p>"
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


def flat(shape):
    """Drop the template's shape style: its effect reference adds a shadow."""
    style = shape._element.find(qn("p:style"))
    if style is not None:
        shape._element.remove(style)
    return shape


def code_box(slide, x, y, w, h, lines, size=10.5):
    shp = slide.shapes.add_shape(1, Inches(x), Inches(y), Inches(w), Inches(h))  # rectangle
    shp.name = "Label example"
    shp.fill.solid()
    shp.fill.fore_color.rgb = RGBColor.from_string("F2F4F3")
    shp.line.fill.background()
    shp.shadow.inherit = False
    flat(shp)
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
    flat(shp)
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
        flat(b)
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
            flat(a)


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
              "the line that caused it and boxes that line.")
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
    "You edit a config file, read the docs, check `ls` … and ten minutes later the program !!fails!!",
    "The error shows **where the program stopped**, !!not!! **where you made the mistake**",
    "So you scroll back, reopen files and try to remember what you typed",
], name="Hook")
text_box(s, 0.6, 4.35, 7.0, 0.45, [("h", "Our idea: a dashcam for your screen")], name="Idea header")
flow_boxes(s, 0.6, 4.9, ["Keep recording", "An error appears", "Rewind to the cause"],
           w=2.0, h=0.7, gap=0.5, size=14)
text_box(s, 0.6, 5.8, 7.0, 0.8, [("t", "Like a dashcam, but it only records the windows you approve.")],
         name="Idea text")
px, py, pw, ph = picture(s, "dashcam_user.jpg", 7.95, 2.25, 4.78, 3.9, "A dashcam mounted on a windshield; its "
                         "screen shows the road ahead that it is recording.", "center")
text_box(s, px, py + ph + 0.1, pw, 0.4, [("c", "A dashcam records all the time, so you can rewind after an "
                                         "incident.")], name="Caption")

# 3. Problem -----------------------------------------------------------------
s = content("Problem: The Error You See Is Not the Mistake You Made",
            "Problem and motivation (about 1.5 minutes with the next slide). Walk the timeline left to right: the "
            "typo is typed in config.py, the README and ls show the correct name, then the program fails. A colleague "
            "who watched the screen could point back to panel (a); ScreenSense should do the same, and then, if the "
            "user agrees, ask an AI model to explain how to fix it (Step 2 on slide 9).")
_, _, _, ph = picture(s, "teaser.png", 0.6, 1.8, 12.13, 2.75, "Timeline of four windows: config.py with the misspelled "
                      "file studnets.csv 21 seconds earlier, a README and a directory listing with the correct name, "
                      "and the FileNotFoundError now; an arrow points from the error back to the config line.", "center")
text_box(s, 0.6, 1.8 + ph + 0.06, 12.13, 0.25, [("c", "Schematic of a recorded screen history: the cause (a) was on "
                                                       "screen 21 s before the error (d); (b) and (c) are look-alike distractors.")], name="Caption")
text_box(s, 0.6, 1.8 + ph + 0.42, 12.13, 6.95 - (1.8 + ph + 0.42), [
    "**The mistake comes first:** a typo typed minutes earlier surfaces later, as an error in another window",
    "**Assistants see only the current screen:** the user has to remember, find and paste the context",
    "**Our goal,** from the visible error alone:",
    ("n", "**1. Box the line:** find the earlier frame that shows the causing line, and draw a box around it"),
    ("n", "**2. Fix:** use AI to guide you through how to fix it"),
], name="Bullets")

# 4. Challenges ----------------------------------------------------------------
s = content("Why Is This Hard?",
            "Three real screenshots from our test set. Left: the mistake is one letter, inventry instead of inventory. "
            "Middle: same error, but this window is not the cause; the project docs also mention inventory.csv and "
            "CSV_PATH, so a method that matches words from the error can pick it. Right: a different error, 'str' "
            "object cannot be interpreted as an integer; the cause is EPOCHS = \"10\", and the error never mentions "
            "EPOCHS or 10, so there is no word to search for. Green box = the cause, orange box = a look-alike. "
            "And all of this has to stay on the user's computer.")
CW = (12.13 - 2 * 0.35) / 3
for i, (err, img, head, text, alt) in enumerate([
    ("Error: `No such file or directory: 'inventry.csv'`", "c4_letter.png", "The cause: one wrong letter",
     "`inventry.csv` should be `inventory.csv`. One letter is easy to miss.",
     "Editor screenshot of config.py; the line CSV_PATH = \"inventry.csv\" is boxed in green."),
    ("Same error: `No such file or directory: 'inventry.csv'`", "c4_lookalike.png",
     "Not the cause: look-alike",
     "The docs also mention `inventory.csv` and `CSV_PATH`, so a word search can pick this window instead.",
     "Project documentation page; the line 'Related settings: inventory.csv, CSV_PATH' is boxed in orange."),
    ("Error: `'str' object cannot be interpreted as an integer`", "c4_noshared.png", "The cause: no shared words",
     "The error never says `EPOCHS` or `10`. You must understand that `\"10\"` is text, not a number.",
     "Editor screenshot of config.py; the line EPOCHS = \"10\" is boxed in green."),
]):
    x = 0.6 + i * (CW + 0.35)
    text_box(s, x, 1.8, CW, 0.55, None, name=f"Error {i + 1}", anchor="b",
             raw_paras=f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml(err, 12, RED)}</a:p>')
    _, _, _, ph = picture(s, img, x, 2.45, CW, 2.3, alt)
    text_box(s, x, 2.45 + ph + 0.15, CW, 1.7, [("h", head), ("t", text)], name=f"Challenge {i + 1}")
text_box(s, 0.6, 6.45, 12.13, 0.45, [("t", "**And it has to stay private:** only approved windows are recorded, and "
                                         "nothing leaves the computer without the user's consent.")], name="Privacy")

# 5. Task: input, output, evaluation -------------------------------------------------
s = content("Task: Input, Output and Evaluation",
            "One real test episode. Input: every screenshot recorded from the approved windows; the last one shows the "
            "error, ModuleNotFoundError: No module named 'matpletlib'. The error text is read from that screenshot by "
            "OCR. Output: the earlier screenshot that caused it, 21 seconds earlier, with a box on import "
            "matpletlib.pyplot as plt. We score two things: is the top-ranked screenshot right (Top-1), and does the "
            "box cover the right line (Loc@0.5: predicted and true box overlap by at least half, IoU >= 0.5). "
            "Precision and recall check every earlier screenshot. Methods see only pixels and OCR text, never the "
            "source code.")
text_box(s, 0.6, 1.8, 12.13, 0.4, None, name="Input label", raw_paras=(
    '<a:p><a:pPr algn="l"><a:buNone/></a:pPr>'
    + runs_xml("**Input:** every recorded screenshot. The last one shows the error: ", 15)
    + runs_xml("`ModuleNotFoundError: No module named 'matpletlib'`", 14, RED) + "</a:p>"))
_, _, _, ph = picture(s, "c5_input.png", 0.6, 2.25, 12.13, 1.5, "Nine screenshots of one recording in time order, "
                      "from 25 seconds before the error to the error screen, which is outlined in red.")
y = 2.25 + ph + 0.35
text_box(s, 0.6, y, 6.6, 0.4, [("t", "**Output:** the earlier screenshot that caused it, with a box on the line")],
         name="Output label")
_, _, _, oh = picture(s, "c5_output.png", 0.6, y + 0.45, 6.6, 2.2, "Editor screenshot of plots.py from 21 seconds "
                      "before the error; the line import matpletlib.pyplot as plt is boxed in blue.")
text_box(s, 0.6, y + 0.45 + oh + 0.05, 6.6, 0.3, [("c", "This screenshot is from 21 s before the error. The mistake: "
                                                        "matpletlib should be matplotlib.")], name="Output note")
text_box(s, 7.6, y, 5.13, 3.0, [
    ("h", "How we score it"),
    "**Right screenshot?** The top-ranked screenshot shows the line (Top-1)",
    "**Right line?** The box covers at least half of the true line (Loc@0.5)",
    "**Precision / recall:** every earlier screenshot, cause or not",
], name="Scoring")

# 5. Dataset 1 -----------------------------------------------------------------
s = content("Dataset 1: ScreenSense-Bench (Built by Us)",
            "Dataset (about 2 minutes with the next slide). We generated the data ourselves: no public dataset links "
            "screen recordings to the earlier cause of an error, and recording real developers' screens is exactly "
            "the privacy problem the app avoids. The label box is [x, y, width, height] in pixels.")
_, _, _, ph = picture(s, "fig_dataset.png", 0.6, 1.85, 7.4, 3.0, "Top: one episode as a strip of seven frames, with the "
                      "frame showing the causing line in green and the error frame in red. Bottom: four labelled "
                      "causing lines in different themes, fonts and scales.")
text_box(s, 0.6, 1.85 + ph + 0.05, 7.4, 0.25, [("c", "(a) One recording: green = causing line, red = error. "
                                                    "(b) Different themes, fonts and scales.")], name="Caption")
text_box(s, 0.6, 5.28, 7.4, 0.35, [("t", "**Size and splits:** 320 recordings, 2,028 screenshots, 8 error types")],
         name="Size")
bx = 0.6
for label, count, fill in [("Train", 200, GREEN), ("Validation", 48, "A49665"), ("Test", 72, "5B6670")]:
    bw = 7.4 * count / 320                  # segment width proportional to the number of recordings
    seg = s.shapes.add_shape(1, Inches(bx), Inches(5.72), Inches(bw), Inches(0.55))
    seg.name = f"Split {label}"
    seg.fill.solid()
    seg.fill.fore_color.rgb = RGBColor.from_string(fill)
    seg.line.color.rgb = RGBColor.from_string("FFFFFF")
    seg.line.width = Pt(2)
    seg.shadow.inherit = False
    style = seg._element.find(qn("p:style"))   # drop the template's shape style (its effect adds a shadow)
    if style is not None:
        seg._element.remove(style)
    tf = seg.text_frame
    tf.margin_left = tf.margin_right = Inches(0.03)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = f"{label} {count}" if bw > 1.4 else f"{label[:3]}. {count}"
    r.font.name, r.font.size, r.font.bold = "Arial", Pt(14), True
    r.font.color.rgb = RGBColor.from_string("FFFFFF")
    bx += bw
text_box(s, 0.6, 6.33, 7.4, 0.3, [("c", "Each error type has 40 recordings: 25 train, 6 validation, 9 test. "
                                        "Test recordings are never used for training.")], name="Split note")
text_box(s, 8.4, 1.95, 4.33, 4.9, [
    ("h", "Why we built it"),
    "No public dataset links screen recordings to the cause of an error",
    "Same format as the app's recordings: PNG screenshots + metadata.json",
    ("h", "Labels"),
    "For every screenshot: does it show the causing line, and where is it (a box)",
    ("h", "Made hard on purpose"),
    "Look-alike windows: `ls`, READMEs and helper files show the correct name",
    "4 editor + 3 terminal themes, 5 fonts, 1× and 2× scale",
], name="Bullets")

# 6. Dataset 2 -----------------------------------------------------------------
s = content("Dataset 2: Real VS Code Screenshots (CodeSCAN)",
            "Why a second dataset: our own test set comes from the same generator as training, so a perfect score there "
            "could just mean the model knows our rendering. CodeSCAN is a public set of real VS Code screenshots. We "
            "pick one real code line as the cause, create the matching error, and use other files of the same "
            "project as look-alikes. Only for testing, never for training.")
_, _, _, ph = picture(s, "ood_example.png", 0.6, 1.85, 6.4, 2.95, "A real VS Code screenshot of a matplotlib script; "
                      "line 28, ax.spines['right'].set_color('none'), is boxed in green (label) and blue (prediction).")
text_box(s, 0.6, 1.85 + ph + 0.05, 6.4, 0.3, [("c", "Example: the error is KeyError: 'right'. Green = the true line, "
                                                     "blue = our model's box.")], name="Caption")
text_box(s, 0.6, 5.22, 6.6, 0.35, [("t", "**Size:** 275 cases, 1,288 screenshots, 127 projects, 6 error types")],
         name="Size")
seg = s.shapes.add_shape(1, Inches(0.6), Inches(5.62), Inches(6.4), Inches(0.5))
seg.name = "Split Test"
seg.fill.solid()
seg.fill.fore_color.rgb = RGBColor.from_string("5B6670")
seg.line.fill.background()
seg.shadow.inherit = False
if seg._element.find(qn("p:style")) is not None:
    seg._element.remove(seg._element.find(qn("p:style")))
p = seg.text_frame.paragraphs[0]
p.alignment = PP_ALIGN.CENTER
r = p.add_run()
r.text = "Test 275: all of it is test data"
r.font.name, r.font.size, r.font.bold = "Arial", Pt(14), True
r.font.color.rgb = RGBColor.from_string("FFFFFF")
text_box(s, 0.6, 6.17, 6.4, 0.3, [("c", "No training or validation data comes from CodeSCAN.")], name="Split note")
text_box(s, 7.45, 1.95, 5.28, 4.5, [
    ("h", "Why a second dataset"),
    "Our own test set looks like our training data. Real screenshots check that the model works on real screens",
    ("h", "Source"),
    "12,000 real VS Code screenshots: about 100 themes, 25 fonts, exact line boxes",
    ("h", "How we built each case"),
    "**Cause:** one real code line (import, file path, dict key, …); we create the matching error",
    "**Look-alikes:** other files of the same project",
], name="Bullets")
text_box(s, 0.6, 6.62, 12.13, 0.3, [("c", "Data: A. Naumann, F. Hertlein, J. Höllig, L. Cazzonelli, S. Thoma. CodeSCAN: "
                                          "ScreenCast ANalysis for Video Programming Tutorials. VISAPP 2025. "
                                          "Academic use only.")], name="Citation")

# 7. System -------------------------------------------------------------------
s = content("Method: ScreenSense System Architecture",
            "Methodology (about 3 minutes for this and the next two slides). The top row runs continuously at one "
            "frame per second, only for approved windows. The bottom row runs when an error appears. The scoring "
            "block in the middle is where the compared methods differ.")
_, _, _, ph = picture(s, "system_final.png", 0.6, 1.8, 12.13, 3.2, "Architecture. Recording row: approval, consent "
                      "gate, capture (WGC on Windows, Quartz on macOS), keyframes, OCR index, memory with image features. "
                      "Query row: live error, query, find the cause on the laptop (line reranker keeps the top 3 frames, "
                      "then 4-bit Qwen3-VL-2B scores them), rank and ground, evidence.", "center")
text_box(s, 0.6, 1.8 + ph + 0.22, 5.9, 1.4, [
    "**Consent gate:** window id, PID and process start time re-checked on every frame; recording stops if any changes",
    "**Two platforms:** one platform layer; we added the macOS backend (Quartz capture, `libproc` identity)",
], name="Left bullets")
text_box(s, 6.83, 1.8 + ph + 0.22, 5.9, 1.4, [
    "**While recording:** 1 screenshot per second, duplicates dropped, OCR rows; Qwen's image part is computed now",
    "**When an error appears:** the reranker keeps the top 3 screenshots; 4-bit Qwen3-VL-2B picks one and boxes the "
    "line (about 5 s on an 8 GB MacBook)",
], name="Right bullets")
text_box(s, 0.6, 6.62, 12.13, 0.3, [("c", "Our final, lightweight pipeline, measured on the laptop. The desktop app "
                                          "itself still runs our first-version rules.")], name="Note")

# 7b. Two steps: find, then explain -------------------------------------------------
s = content("How ScreenSense Helps: Find, Then Explain",
            "Two steps. Step 1 finds where the mistake is: given the error and the recorded history, it returns the "
            "earlier screenshot and boxes the causing line, on the user's computer. Our first version does this "
            "with hand-written regular expressions that pull a missing file or module name out of the error; this "
            "project replaces them with learned models and measures them. Step 2 is optional: after the user clicks "
            "AI analysis and agrees in a consent dialog, the found screenshot and its OCR text are sent to a cloud "
            "model, Claude Opus 5.5 through the Claude API or gpt-5-mini through the OpenAI API, whichever key is "
            "set. It explains the error and how to fix it; the demo video shows its answers. Step 2 is the same "
            "whichever Step 1 method is used, and we did not evaluate it.")
flow_boxes(s, 0.6, 1.95, ["Step 1: Find where", "Step 2: Explain how to fix"], w=5.6, h=0.6, gap=0.93, size=16)
text_box(s, 0.6, 2.8, 5.6, 3.3, [
    "**Input:** the error on screen + the recorded screen history",
    "**Output:** the earlier screenshot, with a box on the causing line",
    "Runs on the user's computer, no network",
    "**Our first version** (Checkpoints 1–2): hand-written text rules (regular expressions)",
    ("s", "e.g. from “No module named 'numpy'” take `numpy`, then find a line containing it"),
    "**This project:** learned models instead of the rules; the 4-bit 2B model runs on the laptop",
], name="Step 1")
text_box(s, 7.13, 2.8, 5.6, 3.3, [
    "**Optional:** only if the user clicks “AI analysis” and agrees",
    "Sends the found screenshot and its text to Claude (Claude Opus 5.5) or OpenAI (gpt-5-mini)",
    "**Output:** why the error happened and how to fix it; the user can ask follow-up questions",
    "The same for every Step 1 method; not part of our evaluation",
], name="Step 2")
card(s, 0.6, 5.95, 12.13, 0.9, [("t", "**This project improves and measures Step 1.** Why only Step 1: once the "
                                      "right line is found, AI can tell you the correct fix (in our demo, Claude fixed "
                                      "all 9 examples). Finding that line is the hard part.")], name="Scope")

# Results files read by slides 10-12 ---------------------------------------------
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


# 10. Methods and results (tables from the report) -----------------------------------------
s = content("Methods We Compared and How Well They Did",
            "Methods and results (notes come from presentation/script.md).")
LX, LW = 0.6, 6.6
w3, h3 = Image.open(IMG / "paper_tab3.png").size
text_box(s, LX, 1.72, LW, 0.35, [("p", "**Dataset 1 · Our test set** (72 recordings): Table 3")], name="Tab3 label")
picture(s, "paper_tab3.png", LX, 2.05, LW, h3 * LW / w3, "Table 3 of the report: retrieval and localization on the "
        "ScreenSense-Bench test split for random, recency, BM25, ScreenSense rules, the learned rerankers, Qwen2.5-VL-3B "
        "zero-shot and with LoRA, and the hybrid.")
yt = 2.05 + h3 * LW / w3 + 0.3
text_box(s, LX, yt, LW, 6.95 - yt, [
    ("m", "**ScreenSense rules** = hand-written text templates; **BM25** = word search; **reranker** = our small "
          "network on 20 clues per text line; **Qwen** looks at the screenshot, says yes / no and copies the line"),
    ("m", "**Best:** Qwen2.5-VL-3B + LoRA: 100% right screenshot, 90.3% right line; train ≈ test"),
    ("m", "**Real screens:** it still finds the screenshot (94.5%), but the box drops to 29.1%, because the box comes "
          "from OCR"),
    ("c", "Top-1 = right screenshot; Loc@.5 = box on the right line; P / R = precision / recall. All in %."),
], name="Takeaways")
RX, RW = 7.65, 5.08
ws, hs = Image.open(IMG / "paper_splits.png").size
text_box(s, RX, 1.72, RW, 0.35, [("p", "**Dataset 1 · Training vs. test** (200 / 72 recordings)")], name="Splits label")
picture(s, "paper_splits.png", RX, 2.05, RW, hs * RW / ws, "Training versus test results for BM25, ScreenSense rules, "
        "the MLP reranker and Qwen2.5-VL-3B zero-shot and with LoRA: top-1, Loc@.5, precision and recall.")
y5 = 2.05 + hs * RW / ws + 0.3
w5, h5 = Image.open(IMG / "paper_tab5.png").size
text_box(s, RX, y5, RW, 0.35, [("p", "**Dataset 2 · Real VS Code screenshots** (275): Table 5")],
         name="Tab5 label")
picture(s, "paper_tab5.png", RX, y5 + 0.33, RW, h5 * RW / w5, "Table 5 of the report: the same methods on 275 real VS "
        "Code screenshot episodes from CodeSCAN.")

# 11. Training, making it small, server and laptop results -----------------------------------
s = content("Small Models: Train on the Server, Test on the Laptop",
            "Training, compression and results (notes come from presentation/script.md).")
flow_boxes(s, 0.6, 1.8, ["1. Train on a GPU server",
                         "2. Make it small: 4-bit",
                         "3. Test on an 8 GB MacBook"], w=3.6, h=0.55, gap=0.665, size=14)
text_box(s, 0.6, 2.5, 12.13, 0.95, [
    ("p", f"**Train:** GPU server, 8× NVIDIA Quadro RTX 5000. All four models: same 951 examples, same LoRA recipe, "
          f"{min(MINUTES)}–{max(MINUTES)} min each."),
    ("p", "**Make it small:** merge the LoRA weights into the model; store the weights in 4 bits (MLX)."),
    ("p", "**Test:** server, full size (Datasets 1 and 2); MacBook, 4-bit (Dataset 1)."),
], name="Setup")
w6, h6 = Image.open(IMG / "paper_tab6.png").size
TW = 6.9
picture(s, "paper_tab6.png", 0.6, 3.55, TW, h6 * TW / w6, "Table 6 of the report: four backbones with their 4-bit size, "
        "results on Dataset 1 and Dataset 2 on the GPU server, results in 4-bit on an 8 GB MacBook, and seconds per "
        "screenshot.")
text_box(s, 0.6, 3.55 + h6 * TW / w6 + 0.08, TW, 0.8, [("c", "Table 6 of the report. Dataset 1 = our test set (72); "
                                                            "Dataset 2 = real screenshots (275). GPU = full size, on the "
                                                            "server; Mac 4-bit = compressed, on the MacBook. T-1 = right "
                                                            "screenshot; Loc = right line (%); GB = 4-bit size; s/fr. = "
                                                            "seconds per screenshot. –: not reported; SmolVLM's MLX "
                                                            "version does not match its server scores.")],
         name="Tab6 caption")
text_box(s, 7.9, 3.6, 4.83, 3.3, [
    ("m", f"**Qwen3-VL-2B is the pick:** as accurate as the 3B; {odt('qwen3vl2b', 'disk_gb', '.1f')} GB "
          f"({odt('qwen3vl2b', 'peak_memory_gb', '.1f')} GB of memory while running)"),
    ("m", "**4-bit keeps the accuracy:** Mac scores match the server"),
    ("m", "**Below 1B fails:** SmolVLM is near random on real screenshots"),
    ("m", f"**About {odt('qwen3vl2b', 'mean_cascade_cached_s', '.0f')} s per error on the Mac:** only the top 3 "
          "screenshots are checked; the image part is computed while recording"),
], name="Takeaways")

# 12. Recap and limitations -------------------------------------------------------------
s = content("Recap and Limitations",
            "Recap and limitations (notes come from presentation/script.md).")
text_box(s, 0.6, 1.9, 5.9, 4.9, [
    ("h", "Recap"),
    "**Problem:** the error shows where the program stopped, not where you made the mistake",
    "**What we built:** ScreenSense finds the earlier screenshot and boxes the line, on your computer; AI then "
    "explains the fix",
    "**Result:** right screenshot 13.9% (first version) → 100% (fine-tuned Qwen); 94.5% on real screenshots",
    f"**On a laptop:** 2B model, 4-bit, {odt('qwen3vl2b', 'disk_gb', '.1f')} GB, about "
    f"{odt('qwen3vl2b', 'mean_cascade_cached_s', '.0f')} s per error",
], name="Recap")
text_box(s, 6.83, 1.9, 5.9, 4.9, [
    ("h", "Limitations → next steps"),
    "**The box depends on OCR,** which misses many lines on real screens → let the model draw the box",
    "**Trained only on generated data** → add a few real recordings, with consent",
    "**Mac tested only on Dataset 1** → also run the real screenshots on the Mac",
    "**The app still uses the first-version rules** → put the 2B model into the app",
], name="Limitations")

# 13. Team (not counted) --------------------------------------------------
s = content("Team and Contributions",
            "Team (notes come from presentation/script.md).")
text_box(s, 0.6, 1.95, 12.13, 4.8, [
    ("h", "Group 4"),
    "**Rishitha Adapa:** [contribution]",
    "**Jiaxiang Zhang:** finding the cause (Step 1)",
    ("s", "Datasets: built ScreenSense-Bench and the real-screenshot test (CodeSCAN)"),
    ("s", "Models: trained and tested the reranker, Qwen + LoRA, and the small 4-bit models on the Mac"),
    "**Lakshmi Deepak Chidagam:** [contribution]",
], name="Members")

# 14. Q&A -------------------------------------------------------------------------------
s = new_slide(TITLE_BG, "Likely questions. Why synthetic data? Exact line labels and no recording of real people's "
              "screens; CodeSCAN checks real rendering. Is 100% top-1 overfitting? In-distribution; on real screenshots "
              "it is 94.5%. Why not a cloud model? Screen history should stay on the device: Qwen3-VL-2B in 4-bit runs on an "
              "8 GB MacBook with the same accuracy, and models below 1B fail on real screenshots. Why "
              "is Loc low on real screens? The box comes from Tesseract, which finds the line in only 38.5% of them. "
              "Where did what run? Training, merging and 4-bit conversion on the university GPU server; the "
              "4-bit models were tested on an 8 GB M2 MacBook on our 72-episode test; the real screenshots were "
              "tested on the server only.")
text_box(s, 3.2, 2.3, 9.5, 1.0, None, name="Title", anchor="b", raw_paras=(
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("Thank You · Questions?", 36, GREEN, True)}</a:p>'))
text_box(s, 3.2, 3.6, 9.5, 1.2, None, name="Details", raw_paras=(
    f'<a:p><a:pPr algn="l"><a:spcAft><a:spcPts val="600"/></a:spcAft><a:buNone/></a:pPr>{runs_xml("Group 4: Rishitha Adapa, Jiaxiang Zhang, Lakshmi Deepak Chidagam", 16)}</a:p>'
    f'<a:p><a:pPr algn="l"><a:spcAft><a:spcPts val="300"/></a:spcAft><a:buNone/></a:pPr>{runs_xml("Code, report and slides: github.com/JiaxiangCxx/Multimodal-Screen-Context-Assistant", 13, GRAY)}</a:p>'
    f'<a:p><a:pPr algn="l"><a:buNone/></a:pPr>{runs_xml("Demo (video + interactive): jiaxiangcxx.github.io/Multimodal-Screen-Context-Assistant", 13, GRAY)}</a:p>'))

# Speaker notes come from presentation/script.md: "## Slide N" sections with **Point:**, **Say:** and optional
# **Backup answers:** fields (the Chinese 要点 line is for the team and is not copied into the notes).
SCRIPT = Path(__file__).resolve().parent / "script.md"


def load_script(path):
    notes = {}
    for sec in re.split(r"^## Slide ", path.read_text(), flags=re.M)[1:]:
        num = int(sec.split()[0])
        fields = dict(re.findall(r"^\*\*(Point|Say|Backup answers):\*\*[ \t]*(.*?)(?=^\*\*\w|\Z)", sec,
                                 flags=re.M | re.S))
        say = " ".join(fields.get("Say", "").split())
        text = f"POINT: {' '.join(fields.get('Point', '').split())}\n\nSAY: {say}"
        if "Backup answers" in fields:
            items = [l.strip()[2:] for l in fields["Backup answers"].splitlines() if l.strip().startswith("- ")]
            text += "\n\nBACKUP ANSWERS:\n" + "\n".join("• " + i for i in items)
        notes[num] = text
    return notes


if SCRIPT.exists():
    NOTES = load_script(SCRIPT)
    for k, slide in enumerate(prs.slides, 1):
        if k in NOTES:
            slide.notes_slide.notes_text_frame.text = NOTES[k]
    print("notes from", SCRIPT.name, "for", len(NOTES), "slides")

prs.save(str(OUT))
print("saved", OUT, "slides:", len(prs.slides))
