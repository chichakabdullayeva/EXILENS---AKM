"""Paginated PDF of the active workspace filters."""
from collections import Counter
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle


def report_pdf(company, rows):
    stream = BytesIO()
    font = "ExilensVera"
    pdfmetrics.registerFont(TTFont(font, str(Path(reportlab.__file__).parent / "fonts" / "Vera.ttf")))
    doc = SimpleDocTemplate(stream, title="EXILENS exposure report", leftMargin=17*mm,
                            rightMargin=17*mm, topMargin=17*mm, bottomMargin=18*mm)
    body = ParagraphStyle("Body", fontName=font, fontSize=9, leading=13)
    title = ParagraphStyle("Title", parent=body, fontSize=18, leading=24)
    def cell(value):
        return Paragraph(escape(str(value)), body)
    levels = Counter(row["Risk"] for row in rows)
    logo = Path(__file__).resolve().parents[1] / "branding" / "exilens.png"
    story = [Image(str(logo), width=48*mm, height=48*214/820*mm, hAlign="LEFT"),
             Spacer(1, 8), Paragraph("External exposure report", title), cell(company),
             cell(datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")), Spacer(1, 10),
             cell(f"{len(rows)} indicators | High {levels['HIGH']} | Medium {levels['MEDIUM']} | Low {levels['LOW']}"),
             Spacer(1, 8)]
    keys = ("Indicator (masked)", "Source", "Risk", "BPS", "TCS", "Attribution")
    table = [[cell(x) for x in ("Masked indicator", *keys[1:])]]
    table.extend([cell(row[key]) for key in keys] for row in rows)
    grid = LongTable(table, colWidths=[53*mm, 29*mm, 23*mm, 15*mm, 15*mm, 34*mm],
                     repeatRows=1, hAlign="LEFT")
    grid.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#c8deec")),
                              ("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,colors.HexColor("#f0f5f7")]),
                              ("VALIGN",(0,0),(-1,-1),"TOP")]))
    def footer(canvas, document):
        canvas.setFont(font, 8)
        canvas.drawRightString(document.pagesize[0]-17*mm, 10*mm, f"EXILENS  |  {document.page}")
    doc.build(story+[grid], onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue()
