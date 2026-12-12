"""Executive summary as a PDF for management: posture, key figures against the previous period, open incidents,
top findings, response times and recommended actions. Masked indicators only, like every other export."""
from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FONT = "ExilensVera"
BOLD = "ExilensVeraBold"
LEVEL_COLOURS = {"Critical": "#b42318", "Elevated": "#c4320a", "Guarded": "#b54708", "Low": "#027a48"}
FIGURES = (("findings", "New findings"), ("high", "High risk"), ("confirmed", "Confirmed exposures"),
           ("secrets", "Exposed credentials and secrets"), ("escalations", "Escalations"),
           ("dismissed", "Rejected or false positive"))


def _fonts():
    base = Path(reportlab.__file__).parent / "fonts"
    pdfmetrics.registerFont(TTFont(FONT, str(base / "Vera.ttf")))
    pdfmetrics.registerFont(TTFont(BOLD, str(base / "VeraBd.ttf")))


def change(now, before):
    if now == before:
        return "no change"
    diff = now - before
    if not before:
        return f"+{diff}"
    return f"{diff:+d} ({round(100 * diff / before):+d}%)"


def hours(value):
    if value is None:
        return "no data"
    return f"{value:g} h" if value < 48 else f"{value / 24:.1f} days"


def minutes(value):
    if value is None:
        return "no data"
    return f"{value:g} min" if value < 120 else hours(round(value / 60, 1))


def notices(report):
    """Warnings printed above the figures: synthetic demo data, and no verified domain (nothing is monitored)."""
    out = []
    demo = report.get("demo") or {}
    if demo.get("only"):
        out.append("SYNTHETIC DEMO DATA: every finding in this summary is synthetic training data, not a real "
                   "exposure of this organisation.")
    elif demo.get("findings"):
        out.append(f"Includes {demo['findings']} synthetic demo finding(s); leave synthetic demo data out in the "
                   "report filters for real results only.")
    if not report["coverage"]["verified_domains"]:
        out.append("No domain is verified yet, so automatic monitoring is not running for this workspace.")
    return out


def executive_pdf(report):
    _fonts()
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, title="EXILENS executive exposure summary", leftMargin=17*mm, rightMargin=17*mm,
                            topMargin=15*mm, bottomMargin=18*mm)
    body = ParagraphStyle("Body", fontName=FONT, fontSize=9, leading=12.5)
    small = ParagraphStyle("Small", parent=body, fontSize=8, leading=10.5, textColor=colors.HexColor("#475467"))
    head = ParagraphStyle("Head", parent=body, fontName=BOLD, fontSize=11, leading=15, spaceBefore=8, spaceAfter=4)
    title = ParagraphStyle("Title", parent=body, fontName=BOLD, fontSize=18, leading=23)

    def p(text, style=body):
        return Paragraph(escape(str(text)), style)

    def grid(rows, widths, header=True):
        table = Table(rows, colWidths=widths, hAlign="LEFT", repeatRows=1 if header else 0)
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#d0d5dd")),
                 ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        if header:
            style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f6")))
        table.setStyle(TableStyle(style))
        return table

    period = report["period"]
    coverage = report["coverage"]
    start = datetime.fromisoformat(period["start"]).strftime("%Y-%m-%d")
    end = datetime.fromisoformat(period["end"]).strftime("%Y-%m-%d %H:%M UTC")
    logo = Path(__file__).resolve().parents[1] / "branding" / "exilens.png"
    posture = report["posture"]
    hex_colour = LEVEL_COLOURS.get(posture["level"], "#344054")
    colour = colors.HexColor(hex_colour)
    banner = Table([[Paragraph(f'<font name="{BOLD}" size="13" color="{hex_colour}">'
                               f'{escape(posture["level"])}</font>  ·  {escape(posture["trend"])}', body)],
                    [p(f'{posture["reason"]} {posture["trend_reason"]}', small)]],
                   colWidths=[176*mm], hAlign="LEFT")
    banner.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, colour), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                                ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))

    story = [Image(str(logo), width=42*mm, height=42*214/820*mm, hAlign="LEFT"), Spacer(1, 6),
             p("Executive exposure summary", title), p(report["company"]),
             p(f"Last {period['days']} days: {start} to {end}, compared with the {period['days']} days before.", small),
             p(f"Coverage: {coverage['verified_domains']} verified domain(s), {coverage['assets']} registered "
               f"asset(s), findings from {coverage['sources']} source type(s). Indicators are masked; passwords and "
               "secrets are never stored or exported.", small),
             Spacer(1, 8), banner]
    warnings = notices(report)
    if warnings:
        box = Table([[p(text, body)] for text in warnings], colWidths=[176*mm], hAlign="LEFT")
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fef0c7")),
                                 ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#b54708")),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story += [Spacer(1, 6), box]

    story.append(p("Key figures", head))
    rows = [[p("Measure"), p("This period"), p("Previous period"), p("Change")]]
    for key, label in FIGURES:
        rows.append([p(label), p(report["current"][key]), p(report["previous"][key]),
                     p(change(report["current"][key], report["previous"][key]))])
    story.append(grid(rows, [74*mm, 30*mm, 34*mm, 38*mm]))

    story.append(p("What this means", head))
    for message in report["messages"]:
        story.append(p("• " + message["text"].format(**message["values"])))

    if report["incidents"]:
        story.append(p(f"Open incidents seen in several places ({report['open_incidents']})", head))
        rows = [[p(x) for x in ("Incident", "Indicator (masked)", "Confidence", "Sources", "Priority")]]
        rows += [[p(c["display_id"]), p(c["indicator"]), p(c["confidence"]), p(", ".join(c["sources"])),
                  p(c["business_priority"])] for c in report["incidents"]]
        story.append(grid(rows, [31*mm, 50*mm, 22*mm, 51*mm, 22*mm]))

    if report["top_findings"]:
        story.append(p("Highest-priority findings of the period", head))
        rows = [[p(x) for x in ("Indicator (masked)", "Category", "Risk", "Exposure", "Asset")]]
        rows += [[p(f["indicator"]), p(f["category"]), p(f["risk"]), p(f["exposure"]), p(f["asset"])]
                 for f in report["top_findings"]]
        story.append(grid(rows, [46*mm, 34*mm, 18*mm, 36*mm, 42*mm]))

    now, before = report["response"]["current"], report["response"]["previous"]
    story.append(p("Response times (median)", head))
    story.append(grid([[p(""), p("This period"), p("Previous period")],
                       [p("Time to detect"), p(minutes(now["detection"]["median_minutes"])),
                        p(minutes(before["detection"]["median_minutes"]))],
                       [p("Time to triage"), p(hours(now["triage"]["median_hours"])),
                        p(hours(before["triage"]["median_hours"]))],
                       [p("Time to resolve"), p(hours(now["resolution"]["median_hours"])),
                        p(hours(before["resolution"]["median_hours"]))]], [74*mm, 51*mm, 51*mm]))

    if report["actions"]:
        story.append(p("Recommended actions", head))
        for index, action in enumerate(report["actions"][:6], 1):
            story.append(p(f"{index}. {action['step']} ({action['findings']} finding(s); {action['owner']}, "
                           f"{action['urgency'].lower()})"))


    def footer(canvas, document):
        canvas.setFont(FONT, 8)
        canvas.drawString(17*mm, 10*mm, "EXILENS executive summary  |  confidential")
        canvas.drawRightString(document.pagesize[0] - 17*mm, 10*mm, str(document.page))

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return stream.getvalue()
