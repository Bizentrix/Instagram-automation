import os
from datetime import date, datetime
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, HttpResponse
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import resolve_user_organization
from apps.analytics.analytics_service import resolve_date_window
from apps.social_accounts.models import SocialAccount
from .models import Report
from .report_generator import generate_excel_report, generate_pdf_report
from .serializers import ReportSerializer
from .tasks import generate_report_task


class ReportListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        if not org:
            return Response([])

        qs = Report.objects.filter(organization=org).select_related('generated_by', 'organization').prefetch_related('accounts').order_by('-created_at')

        fmt = request.GET.get('format')
        if fmt and fmt.lower() in ('pdf', 'xlsx'):
            qs = qs.filter(format=fmt.lower())

        status_filter = request.GET.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter.lower())

        return Response(ReportSerializer(qs, many=True).data)

    def post(self, request):
        org = resolve_user_organization(request.user)
        if not org:
            return Response({'detail': 'Organization workspace required.'}, status=status.HTTP_400_BAD_REQUEST)

        title = (request.data.get('title') or '').strip()
        report_type = request.data.get('report_type', 'Executive Summary')
        rep_format = (request.data.get('format') or 'pdf').lower()
        if rep_format not in ('pdf', 'xlsx'):
            rep_format = 'pdf'

        # Resolve date parameters
        date_range_preset = request.data.get('date_range', '30d')
        start_str = request.data.get('date_range_start')
        end_str = request.data.get('date_range_end')

        start_d, end_d, _, _, range_label = resolve_date_window(
            range_key=date_range_preset,
            start_str=start_str,
            end_str=end_str,
        )

        if not title:
            month_label = end_d.strftime('%B %Y')
            title = f"{report_type} — {month_label}"

        metrics = request.data.get('metrics', ['reach', 'engagement', 'followers', 'top_posts'])
        if not isinstance(metrics, list):
            metrics = ['reach', 'engagement', 'followers', 'top_posts']

        report = Report.objects.create(
            organization=org,
            generated_by=request.user,
            title=title,
            report_type=report_type,
            date_range_start=start_d,
            date_range_end=end_d,
            metrics=metrics,
            format=rep_format,
            status='queued',
        )

        # Attach accounts if specific ones selected
        account_ids = request.data.get('accounts') or request.data.get('account_ids') or []
        if isinstance(account_ids, list) and account_ids:
            valid_accounts = SocialAccount.objects.filter(organization=org, id__in=account_ids)
            report.accounts.set(valid_accounts)

        # Trigger generation task asynchronously or inline fallback
        try:
            generate_report_task.delay(report.id)
        except Exception:
            generate_report_task(report.id)

        report.refresh_from_db()
        return Response(ReportSerializer(report).data, status=status.HTTP_201_CREATED)


class ReportDetailView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        org = resolve_user_organization(request.user)
        try:
            report = Report.objects.select_related('generated_by', 'organization').prefetch_related('accounts').get(pk=pk, organization=org)
        except Report.DoesNotExist:
            return Response({'detail': 'Report not found.'}, status=status.HTTP_404_NOT_FOUND)

        return Response(ReportSerializer(report).data)

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        try:
            report = Report.objects.get(pk=pk, organization=org)
        except Report.DoesNotExist:
            return Response({'detail': 'Report not found.'}, status=status.HTTP_404_NOT_FOUND)

        if report.file:
            try:
                report.file.delete(save=False)
            except Exception:
                pass

        report.delete()
        return Response({'detail': 'Report removed successfully.'}, status=status.HTTP_204_NO_CONTENT)


class ReportDownloadView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        org = resolve_user_organization(request.user)
        try:
            report = Report.objects.get(pk=pk, organization=org)
        except Report.DoesNotExist:
            raise Http404('Report does not exist.')

        def _file_available(rep):
            if not rep.file or not rep.file.name:
                return False
            try:
                return default_storage.exists(rep.file.name)
            except Exception:
                return False

        if not _file_available(report):
            # If not yet generated, attempt on-demand generation
            if report.status != 'ready':
                try:
                    generate_report_task(report.id)
                    report.refresh_from_db()
                except Exception as exc:
                    return Response({'detail': f'Report generation failed: {exc}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        if not _file_available(report):
            return Response({'detail': 'Report file has not been compiled yet.'}, status=status.HTTP_404_NOT_FOUND)

        content_type = (
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            if report.format == 'xlsx'
            else 'application/pdf'
        )
        safe_filename = os.path.basename(report.file.name)
        response = FileResponse(report.file.open('rb'), content_type=content_type)
        response['Content-Disposition'] = f'attachment; filename="{safe_filename}"'
        try:
            response['Content-Length'] = report.file.size
        except Exception:
            pass
        return response


class ExportReportView(views.APIView):
    """Instant on-the-fly export stream for direct browser downloads."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        if not org:
            return Response({'detail': 'Organization not found.'}, status=status.HTTP_400_BAD_REQUEST)

        fmt = request.GET.get('format', 'pdf').lower()
        title = request.GET.get('title', 'SocialSync Performance Summary')
        date_range = request.GET.get('date_range', '30d')
        start_str = request.GET.get('date_range_start')
        end_str = request.GET.get('date_range_end')

        start_d, end_d, _, _, _ = resolve_date_window(date_range, start_str, end_str)

        temp_report = Report(
            organization=org,
            generated_by=request.user,
            title=title,
            format=fmt,
            date_range_start=start_d,
            date_range_end=end_d,
            metrics=['reach', 'engagement', 'followers', 'top_posts'],
        )

        if fmt == 'xlsx':
            file_bytes = generate_excel_report(temp_report)
            content_type = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
            filename = f"socialsync_{start_d.isoformat()}_{end_d.isoformat()}.xlsx"
        else:
            file_bytes = generate_pdf_report(temp_report)
            content_type = 'application/pdf'
            filename = f"socialsync_{start_d.isoformat()}_{end_d.isoformat()}.pdf"

        response = HttpResponse(file_bytes, content_type=content_type)
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response
