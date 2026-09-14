from io import BytesIO
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas.sale import InvoiceResponse


def generate_invoice_pdf(invoice: InvoiceResponse, *, timezone_name: str) -> bytes:
    """Render an on-demand PDF invoice from historical sale snapshots using ReportLab."""
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Invoice {invoice.invoice_number}",
    )
    styles = getSampleStyleSheet()
    elements: list = []

    # Header: Business Identity
    elements.append(Paragraph(f"<b>{invoice.business_name}</b>", styles["Title"]))
    contact_parts = [
        p
        for p in (
            invoice.business_address,
            invoice.business_phone,
            invoice.business_email,
            f"Tax ID: {invoice.business_tax_id}" if invoice.business_tax_id else None,
        )
        if p
    ]
    if contact_parts:
        elements.append(Paragraph(" | ".join(contact_parts), styles["Normal"]))
    elements.append(Spacer(1, 6 * mm))

    tz = ZoneInfo(timezone_name)
    issued_local = invoice.issued_at.astimezone(tz).strftime("%Y-%m-%d %H:%M %Z")

    meta_data = [
        ["Invoice Number:", invoice.invoice_number, "Customer:", invoice.customer_name],
        ["Issued Date:", issued_local, "Phone:", invoice.customer_phone or "-"],
        [
            "Sale Status:",
            str(invoice.status),
            "Payment Status:",
            str(invoice.payment_status),
        ],
    ]
    meta_table = Table(meta_data, colWidths=[32 * mm, 55 * mm, 32 * mm, 58 * mm])
    meta_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 6 * mm))

    # Line Items Table
    curr = invoice.currency_code
    table_rows: list[list] = [
        ["Item", "SKU", "Qty", f"Unit ({curr})", f"Disc ({curr})", f"Total ({curr})"]
    ]
    for item in invoice.items:
        table_rows.append(
            [
                Paragraph(item.product_name_snapshot, styles["Normal"]),
                item.sku_snapshot,
                str(item.quantity),
                f"{item.unit_price:,.2f}",
                f"{item.discount_amount:,.2f}",
                f"{item.line_total:,.2f}",
            ]
        )

    items_table = Table(
        table_rows,
        colWidths=[62 * mm, 28 * mm, 15 * mm, 24 * mm, 22 * mm, 26 * mm],
        repeatRows=1,
    )
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(items_table)
    elements.append(Spacer(1, 6 * mm))

    # Totals Summary
    totals_rows = [
        ["Subtotal:", f"{curr} {invoice.subtotal:,.2f}"],
        ["Order Discount:", f"{curr} {invoice.discount_amount:,.2f}"],
        [f"Tax ({invoice.tax_rate}%):", f"{curr} {invoice.tax_amount:,.2f}"],
        ["Grand Total:", f"{curr} {invoice.grand_total:,.2f}"],
        ["Amount Paid:", f"{curr} {invoice.amount_paid:,.2f}"],
        ["Amount Refunded:", f"{curr} {invoice.amount_refunded:,.2f}"],
        ["Outstanding Balance:", f"{curr} {invoice.outstanding_balance:,.2f}"],
    ]
    totals_table = Table(totals_rows, colWidths=[45 * mm, 45 * mm], hAlign="RIGHT")
    totals_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("FONTNAME", (0, 3), (-1, 3), "Helvetica-Bold"),
                ("FONTNAME", (0, 6), (-1, 6), "Helvetica-Bold"),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEABOVE", (0, 3), (-1, 3), 0.6, colors.HexColor("#0F172A")),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    elements.append(totals_table)

    if invoice.notes:
        elements.append(Spacer(1, 6 * mm))
        elements.append(Paragraph(f"<b>Notes:</b> {invoice.notes}", styles["Normal"]))
    if invoice.footer_note:
        elements.append(Spacer(1, 6 * mm))
        elements.append(Paragraph(invoice.footer_note, styles["Italic"]))

    doc.build(elements)
    return buffer.getvalue()
