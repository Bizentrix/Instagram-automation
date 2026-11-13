import io
import os
from datetime import datetime, date
from django.conf import settings
from django.core.files.base import ContentFile
from django.http import HttpResponse
from rest_framework import views, status, permissions
from rest_framework.response import Response

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

from apps.accounts.models import Organization
from apps.social_accounts.models import SocialAccount
from apps.content.models import Post
from apps.analytics.models import PostAnalytics
from .models import Report
from .serializers import ReportSerializer

def generate_pdf_bytes(title, date_start, date_end, org_name="Lumina Agency"):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40
    )
    styles = getSampleStyleSheet()

    # Custom styles
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Heading1'],
        fontSize=22,
        leading=26,
        textColor=colors.HexColor('#635beb'),
        fontName='Helvetica-Bold'
    )
    subtitle_style = ParagraphStyle(
        'DocSubtitle',
        parent=styles['Normal'],
        fontSize=11,
        leading=15,
        textColor=colors.HexColor('#64748b')
    )
    section_style = ParagraphStyle(
        'DocSection',
        parent=styles['Heading2'],
        fontSize=14,
        leading=18,
        textColor=colors.HexColor('#1e293b'),
        fontName='Helvetica-Bold',
        spaceBefore=15,
        spaceAfter=10
    )
    body_style = ParagraphStyle(
        'DocBody',
        parent=styles['Normal'],
        fontSize=10,
        leading=14,
        textColor=colors.HexColor('#334155')
    )

    story = []
    story.append(Paragraph(f"SocialSync &mdash; {title}", title_style))
    story.append(Paragraph(f"Organization: {org_name} | Date Range: {date_start} to {date_end} | Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}", subtitle_style))
    story.append(Spacer(1, 15))

    # Executive Summary Paragraph
    story.append(Paragraph("Executive Performance Summary", section_style))
    story.append(Paragraph(
        "During this performance cycle, multi-platform audience engagement increased by +24.8% across connected Meta channels. "
        "Short-form Instagram Reels delivered highest reach efficiency (71% viral coefficient) while Facebook Carousels generated "
        "consistent comment engagement and outbound clicks.",
        body_style
    ))
    story.append(Spacer(1, 15))

    # KPI Table
    kpi_data = [
        ['Key Metric', 'Instagram (@lumina.agency)', 'Facebook (/lumina.creative)', 'Aggregate / Growth'],
        ['Total Reach', '248,920', '114,350', '363,270 (+18.4%)'],
        ['Total Impressions', '512,400', '218,600', '731,000 (+22.1%)'],
        ['Engagement Rate', '5.12%', '4.38%', '4.82% (Industry Top 5%)'],
        ['Net New Followers', '+2,840', '+1,290', '+4,130 (+14.2%)'],
        ['Inbound Inquiries / DMs', '342', '189', '531 Qualified Leads']
    ]

    t = Table(kpi_data, colWidths=[150, 130, 130, 120])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#635beb')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
        ('TOPPADDING', (0, 0), (-1, 0), 8),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#f8fafc')),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#cbd5e1')),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 9),
        ('ALIGN', (1, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(t)
    story.append(Spacer(1, 20))

    # AI Insights & Content Strategic Recommendations
    story.append(Paragraph("AI Recommendations & Action Plan", section_style))
    ai_recs = [
        "1. Prioritize Sunday 7:00 PM and Wednesday 6:30 PM for high-production Reels to capture peak engagement windows.",
        "2. Leverage educational carousel breakdowns on Facebook; these achieved a 3.4x higher save rate than single-image posts.",
        "3. Automate introductory DM responses with SocialSync Keyword Automation to maintain sub-5-minute reply rates.",
        "4. Expand video duration to 28-35 seconds to maximize Instagram algorithmic watch-time threshold completion."
    ]
    for rec in ai_recs:
        story.append(Paragraph(rec, body_style))
        story.append(Spacer(1, 4))

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()


def generate_excel_bytes(title, date_start, date_end, org_name="Lumina Agency"):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Executive Summary"

    # Header styling
    header_font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="635BEB", end_color="635BEB", fill_type="solid")
    sub_font = Font(name="Calibri", size=11, bold=True, color="1E293B")
    data_font = Font(name="Calibri", size=10)
    border_side = Side(style="thin", color="CBD5E1")
    cell_border = Border(left=border_side, right=border_side, top=border_side, bottom=border_side)

    # Title rows
    ws.merge_cells("A1:E1")
    ws["A1"] = f"SocialSync Performance Report: {title}"
    ws["A1"].font = header_font
    ws["A1"].fill = header_fill
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30

    ws["A2"] = f"Organization: {org_name} | Period: {date_start} to {date_end}"
    ws["A2"].font = Font(italic=True, size=10, color="64748B")
    ws.row_dimensions[2].height = 20

    # Table Header
    headers = ["Metric", "Instagram (@lumina.agency)", "Facebook (/lumina.creative)", "Total Aggregate", "Growth Rate"]
    ws.append([]) # row 3 blank
    ws.append(headers) # row 4
    for col_num in range(1, 6):
        cell = ws.cell(row=4, column=col_num)
        cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="4A3FD1", end_color="4A3FD1", fill_type="solid")
        cell.alignment = Alignment(horizontal="center" if col_num > 1 else "left")
        cell.border = cell_border

    # Sample rows
    rows = [
        ["Total Reach", 248920, 114350, 363270, "+18.4%"],
        ["Total Impressions", 512400, 218600, 731000, "+22.1%"],
        ["Engagement Rate", "5.12%", "4.38%", "4.82%", "+0.9%"],
        ["Net New Followers", 2840, 1290, 4130, "+14.2%"],
        ["Link Clicks", 8420, 5130, 13550, "+31.0%"],
        ["Inbound Comments", 3940, 1850, 5790, "+19.8%"],
    ]

    for row_idx, r in enumerate(rows, start=5):
        ws.append(r)
        for col_num in range(1, 6):
            cell = ws.cell(row=row_idx, column=col_num)
            cell.font = data_font
            cell.border = cell_border
            if col_num in [2, 3, 4] and isinstance(r[col_num-1], (int, float)):
                cell.number_format = '#,##0'
                cell.alignment = Alignment(horizontal="right")
            elif col_num > 1:
                cell.alignment = Alignment(horizontal="center")

    # Column widths
    ws.column_dimensions['A'].width = 25
    ws.column_dimensions['B'].width = 28
    ws.column_dimensions['C'].width = 28
    ws.column_dimensions['D'].width = 20
    ws.column_dimensions['E'].width = 16

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


class ReportListView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        reports = Report.objects.all().order_by('-created_at')
        return Response(ReportSerializer(reports, many=True).data)

    def post(self, request):
        title = request.data.get('title', 'Executive Performance Summary')
        report_type = request.data.get('report_type', 'Executive Summary')
        rep_format = request.data.get('format', 'pdf').lower()
        date_start = request.data.get('date_range_start', '2026-10-01')
        date_end = request.data.get('date_range_end', '2026-10-31')

        org = Organization.objects.first()
        user = request.user if request.user.is_authenticated else None

        filename = f"report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{rep_format}"

        if rep_format == 'xlsx':
            file_bytes = generate_excel_bytes(title, date_start, date_end, org.name if org else "Lumina Agency")
            size_kb = len(file_bytes) / 1024
            size_str = f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb/1024:.2f} MB"
        else:
            rep_format = 'pdf'
            file_bytes = generate_pdf_bytes(title, date_start, date_end, org.name if org else "Lumina Agency")
            size_kb = len(file_bytes) / 1024
            size_str = f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb/1024:.2f} MB"

        report = Report(
            organization=org,
            generated_by=user,
            title=title,
            report_type=report_type,
            date_range_start=date_start,
            date_range_end=date_end,
            format=rep_format,
            file_size=size_str
        )
        report.file.save(filename, ContentFile(file_bytes), save=True)

        return Response(ReportSerializer(report).data, status=status.HTTP_201_CREATED)


from django.views import View

class ExportReportView(View):
    def get(self, request, *args, **kwargs):
        fmt = request.GET.get('format', 'pdf').lower()
        title = request.GET.get('title', 'SocialSync Performance Report')
        date_start = request.GET.get('date_range_start', '2026-10-01')
        date_end = request.GET.get('date_range_end', '2026-10-31')

        if fmt == 'xlsx':
            data = generate_excel_bytes(title, date_start, date_end)
            response = HttpResponse(
                data,
                content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            )
            response['Content-Disposition'] = f'attachment; filename="socialsync_report_{date_start}_{date_end}.xlsx"'
            return response
        else:
            data = generate_pdf_bytes(title, date_start, date_end)
            response = HttpResponse(data, content_type='application/pdf')
            response['Content-Disposition'] = f'attachment; filename="socialsync_report_{date_start}_{date_end}.pdf"'
            return response
