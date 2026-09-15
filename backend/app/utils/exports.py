import csv
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from html import escape
from io import BytesIO, StringIO
from typing import Any

from fastapi.responses import Response, StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: Any) -> str | int | float | Decimal:
    """Prevent spreadsheet formula injection on string cells while keeping numbers numeric."""
    if value is None:
        return ""
    if isinstance(value, (int, Decimal)):
        return value
    text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return f"'{text}"
    return text


def stream_csv_response(
    *,
    filename: str,
    headers: Sequence[str],
    rows: Iterable[Sequence[Any]],
) -> StreamingResponse:
    """Stream a UTF-8 CSV response with formula-injection protection."""

    def _row_generator() -> Iterable[bytes]:
        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(headers)
        yield buf.getvalue().encode("utf-8")
        buf.seek(0)
        buf.truncate(0)

        for row in rows:
            writer.writerow([sanitize_csv_cell(cell) for cell in row])
            yield buf.getvalue().encode("utf-8")
            buf.seek(0)
            buf.truncate(0)

    return StreamingResponse(
        _row_generator(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def generate_report_pdf_response(
    *,
    filename: str,
    title: str,
    subtitle: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
) -> Response:
    """Generate a clean tabular PDF report using ReportLab."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=title,
    )
    styles = getSampleStyleSheet()
    elements: list[Any] = [
        Paragraph(f"<b>{title}</b>", styles["Title"]),
        Paragraph(subtitle, styles["Normal"]),
        Spacer(1, 5 * mm),
    ]

    table_data: list[list[Any]] = [list(headers)]
    for row in rows:
        table_data.append(["" if c is None else str(c) for c in row])

    table = Table(table_data, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(table)
    doc.build(elements)

    return Response(
        content=buffer.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def generate_supplier_statement_pdf_response(
    *,
    filename: str,
    business_name: str,
    business_contact: str | None,
    supplier_name: str,
    supplier_contact: str | None,
    date_range_label: str,
    currency_code: str,
    opening_balance: str,
    closing_balance: str,
    rows: Sequence[Sequence[str]],
) -> Response:
    """Generate a landscape A4 supplier payable statement PDF with page numbers."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=f"Supplier Statement - {supplier_name}",
    )
    styles = getSampleStyleSheet()
    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

    elements: list[Any] = [
        Paragraph(f"<b>{escape(business_name)}</b> — Supplier Payable Statement", styles["Title"]),
    ]
    if business_contact:
        elements.append(Paragraph(escape(business_contact), styles["Normal"]))
    elements.append(Spacer(1, 2 * mm))
    elements.append(Paragraph(f"<b>Supplier:</b> {escape(supplier_name)}", styles["Normal"]))
    if supplier_contact:
        elements.append(Paragraph(escape(supplier_contact), styles["Normal"]))
    elements.append(
        Paragraph(
            f"<b>Period:</b> {escape(date_range_label)} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Currency:</b> {escape(currency_code)} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Generated:</b> {generated_at}",
            styles["Normal"],
        )
    )
    elements.append(
        Paragraph(
            f"<b>Opening Balance:</b> {escape(currency_code)} {escape(opening_balance)} "
            f"&nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Closing Balance:</b> {escape(currency_code)} {escape(closing_balance)}",
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 4 * mm))

    if not rows:
        elements.append(
            Paragraph(
                "No statement transactions recorded for the selected period.",
                styles["Italic"],
            )
        )
    else:
        headers = [
            "Date",
            "Reference",
            "Type",
            "Description",
            f"Increase ({currency_code})",
            f"Decrease ({currency_code})",
            f"Running Balance ({currency_code})",
        ]
        table_data: list[list[Any]] = [headers]
        for row in rows:
            table_data.append([Paragraph(escape(str(c)), styles["Normal"]) for c in row])

        col_widths = [24 * mm, 32 * mm, 34 * mm, 88 * mm, 31 * mm, 31 * mm, 33 * mm]
        table = Table(table_data, colWidths=col_widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ALIGN", (4, 0), (-1, -1), "RIGHT"),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        elements.append(table)

    elements.append(Spacer(1, 4 * mm))
    elements.append(
        Paragraph(
            "<i>Operational supplier payable statement (not a statutory general ledger).</i>",
            styles["Normal"],
        )
    )

    def _draw_footer(canvas_obj: Any, doc_obj: Any) -> None:
        canvas_obj.saveState()
        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.setFillColor(colors.HexColor("#64748B"))
        canvas_obj.drawRightString(
            landscape(A4)[0] - 12 * mm,
            8 * mm,
            f"Page {doc_obj.page}",
        )
        canvas_obj.restoreState()

    doc.build(elements, onFirstPage=_draw_footer, onLaterPages=_draw_footer)

    return Response(
        content=buffer.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
