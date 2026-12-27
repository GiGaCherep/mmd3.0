import io
import os
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

try:
    FONT_PATH = "C:/Windows/Fonts/arial.ttf"
    if os.path.exists(FONT_PATH):
        pdfmetrics.registerFont(TTFont("Arial", FONT_PATH))
        FONT_NAME = "Arial"
    else:
        FONT_NAME = "Helvetica"
except Exception:
    FONT_NAME = "Helvetica"


def safe_date(dt, fmt="%d.%m.%Y") -> str:
    if not dt:
        return "—"
    try:
        return dt.strftime(fmt)
    except Exception:
        return str(dt)


def _fmt_period(start_date: str, end_date: str) -> str:
    def _f(v: str) -> str:
        if not v:
            return "..."
        try:
            return datetime.strptime(v, "%Y-%m-%d").strftime("%d.%m.%Y")
        except ValueError:
            return v

    if start_date or end_date:
        return f"с {_f(start_date)} по {_f(end_date)}"
    return "за всё время"


def generate_pdf_report(outpatients, medicals, meds, start_date, end_date, report_type="all"):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    elements = []

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("Title", parent=styles["Heading1"], fontName=FONT_NAME, fontSize=16, alignment=1, spaceAfter=20)
    h2_style = ParagraphStyle("H2", parent=styles["Heading2"], fontName=FONT_NAME, fontSize=12, spaceAfter=10, spaceBefore=15)
    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontName=FONT_NAME, fontSize=8, leading=10)
    header_cell_style = ParagraphStyle("HeaderCell", parent=styles["Normal"], fontName=FONT_NAME, fontSize=8, leading=10, textColor=colors.white)

    elements.append(Paragraph(f"Сводный отчет ({_fmt_period(start_date, end_date)})", title_style))
    elements.append(Spacer(1, 10))

    if report_type in ("all", "outpatient"):
        elements.append(Paragraph(f"Амбулаторный приём ({len(outpatients)})", h2_style))
        if outpatients:
            data = [[
                Paragraph("№", header_cell_style), Paragraph("Дата", header_cell_style),
                Paragraph("Военнослужащий", header_cell_style), Paragraph("Диагноз", header_cell_style),
                Paragraph("Исход", header_cell_style),
            ]]
            for i, r in enumerate(outpatients, 1):
                data.append([
                    Paragraph(str(i), cell_style),
                    Paragraph(safe_date(r.visit_date), cell_style),
                    Paragraph(r.serviceman.full_name if r.serviceman else "—", cell_style),
                    Paragraph(r.diagnosis, cell_style),
                    Paragraph(r.outcome or "—", cell_style),
                ])
            t = Table(data, colWidths=[20, 60, 150, 160, 80])
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#005f73")),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
                ("GRID", (0, 0), (-1, -1), 1, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            elements.append(t)
        else:
            elements.append(Paragraph("Нет данных.", styles["Normal"]))

    if report_type in ("all", "medical"):
        elements.append(Paragraph(f"Медицинские записи ({len(medicals)})", h2_style))
        if medicals:
            data = [[
                Paragraph("№", header_cell_style), Paragraph("Дата", header_cell_style),
                Paragraph("Военнослужащий", header_cell_style), Paragraph("Диагноз", header_cell_style),
                Paragraph("Помощь", header_cell_style),
            ]]
            for i, r in enumerate(medicals, 1):
                data.append([
                    Paragraph(str(i), cell_style),
                    Paragraph(safe_date(r.visit_date or r.created_at), cell_style),
                    Paragraph(r.serviceman.full_name if r.serviceman else "—", cell_style),
                    Paragraph(r.diagnosis, cell_style),
                    Paragraph(r.treatment or "—", cell_style),
                ])
            t = Table(data, colWidths=[20, 60, 150, 130, 100])
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#005f73")),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
                ("GRID", (0, 0), (-1, -1), 1, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            elements.append(t)
        else:
            elements.append(Paragraph("Нет данных.", styles["Normal"]))

    if report_type in ("all", "meds"):
        elements.append(Paragraph(f"Выдача медикаментов ({len(meds)})", h2_style))
        if meds:
            data = [[
                Paragraph("№", header_cell_style), Paragraph("Дата", header_cell_style),
                Paragraph("Препарат", header_cell_style), Paragraph("Кому", header_cell_style),
                Paragraph("Кол-во", header_cell_style),
            ]]
            for i, t_ in enumerate(meds, 1):
                sm_name = t_.serviceman.full_name if t_.serviceman else "—"
                med_name = t_.medication.name if t_.medication else "—"
                data.append([
                    Paragraph(str(i), cell_style),
                    Paragraph(safe_date(t_.created_at), cell_style),
                    Paragraph(med_name, cell_style),
                    Paragraph(sm_name, cell_style),
                    Paragraph(f"{abs(t_.amount)} шт.", cell_style),
                ])
            t = Table(data, colWidths=[20, 60, 150, 140, 50])
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#b00020")),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
                ("GRID", (0, 0), (-1, -1), 1, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            elements.append(t)
        else:
            elements.append(Paragraph("Нет данных.", styles["Normal"]))

    doc.build(elements)
    buffer.seek(0)
    return buffer


def generate_dispense_pdf(transactions, med_name, start_date, end_date):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    elements = []

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("Title", parent=styles["Heading1"], fontName=FONT_NAME, fontSize=14, alignment=1, spaceAfter=20)
    cell_style = ParagraphStyle("Cell", parent=styles["Normal"], fontName=FONT_NAME, fontSize=9, leading=11)
    header_cell_style = ParagraphStyle("HeaderCell", parent=styles["Normal"], fontName=FONT_NAME, fontSize=9, leading=11, textColor=colors.white)

    elements.append(Paragraph("ВЕДОМОСТЬ ВЫДАЧИ МЕДИКАМЕНТОВ", title_style))
    elements.append(Paragraph(f"Препарат: <b>{med_name}</b>", styles["Normal"]))
    elements.append(Paragraph(f"Период: {_fmt_period(start_date, end_date)}", styles["Normal"]))
    elements.append(Spacer(1, 15))

    if transactions:
        data = [[
            Paragraph("№", header_cell_style), Paragraph("Дата", header_cell_style),
            Paragraph("Военнослужащий", header_cell_style), Paragraph("Подразделение", header_cell_style),
            Paragraph("Кол-во", header_cell_style), Paragraph("Подпись", header_cell_style),
        ]]
        for i, t_ in enumerate(transactions, 1):
            sm_name = t_.serviceman.full_name if t_.serviceman else "—"
            sm_rank = t_.serviceman.rank if t_.serviceman else ""
            sm_unit = t_.serviceman.unit if t_.serviceman else "—"
            med_form = t_.medication.form if t_.medication and t_.medication.form else "шт."
            data.append([
                Paragraph(str(i), cell_style),
                Paragraph(safe_date(t_.created_at), cell_style),
                Paragraph(f"{sm_name}, {sm_rank}", cell_style),
                Paragraph(sm_unit, cell_style),
                Paragraph(f"{abs(t_.amount)} {med_form}", cell_style),
                Paragraph("__________", cell_style),
            ])
        t = Table(data, colWidths=[20, 60, 200, 120, 50, 80])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#005f73")),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("ALIGN", (2, 1), (2, -1), "LEFT"),
            ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
            ("GRID", (0, 0), (-1, -1), 1, colors.black),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        elements.append(t)
    else:
        elements.append(Paragraph("За выбранный период выдача не производилась.", styles["Normal"]))

    elements.append(Spacer(1, 40))
    signature_data = [
        [Paragraph("Начальник медицинской службы:", styles["Normal"]), Paragraph("_________________________ / _________________ /", styles["Normal"])],
        [Paragraph("Командир подразделения:", styles["Normal"]), Paragraph("_________________________ / _________________ /", styles["Normal"])],
    ]
    sig_table = Table(signature_data, colWidths=[200, 250])
    sig_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), FONT_NAME),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 20),
    ]))
    elements.append(sig_table)

    doc.build(elements)
    buffer.seek(0)
    return buffer