import logging
from datetime import datetime
from celery import shared_task
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.notifications.models import Notification
from apps.reports.models import Report
from apps.reports.report_generator import generate_pdf_report, generate_excel_report

logger = logging.getLogger(__name__)


@shared_task(bind=True)
def generate_report_task(self, report_id):
    """
    Background worker task to compile real analytics data and output PDF or XLSX report files.
    """
    try:
        report = Report.objects.select_related('organization', 'generated_by').prefetch_related('accounts').get(pk=report_id)
    except Report.DoesNotExist:
        logger.error(f"[Report Task] Report with ID {report_id} does not exist.")
        return None

    task_id = self.request.id if hasattr(self, 'request') and self.request else ''
    report.status = 'processing'
    if task_id:
        report.celery_task_id = task_id
    report.save(update_fields=['status', 'celery_task_id'])

    try:
        fmt = (report.format or 'pdf').lower()
        if fmt == 'xlsx':
            file_bytes = generate_excel_report(report)
            ext = 'xlsx'
        else:
            fmt = 'pdf'
            file_bytes = generate_pdf_report(report)
            ext = 'pdf'

        # Compute formatted file size string
        byte_len = len(file_bytes)
        if byte_len < 1024 * 1024:
            size_str = f"{byte_len / 1024:.1f} KB"
        else:
            size_str = f"{byte_len / (1024 * 1024):.2f} MB"

        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        safe_slug = (report.organization.slug or 'org').replace(' ', '_')
        filename = f"report_{safe_slug}_{report.id}_{timestamp}.{ext}"

        report.file.save(filename, ContentFile(file_bytes), save=False)
        report.file_size = size_str
        report.status = 'ready'
        report.error_message = ''
        report.completed_at = timezone.now()
        report.save()

        # In-app notification for the author
        if report.generated_by:
            Notification.objects.create(
                organization=report.organization,
                user=report.generated_by,
                title="Report Ready for Download",
                description=f"Your {fmt.upper()} report '{report.title}' is ready for download ({size_str}).",
                notification_type='success',
                category='reporting',
                status='unread',
                action_link='/reports',
                metadata={'report_id': report.id, 'format': fmt, 'file_size': size_str}
            )

        logger.info(f"[Report Task] Successfully generated {fmt.upper()} report #{report.id} ({size_str})")
        return {
            'report_id': report.id,
            'status': 'ready',
            'file_size': size_str,
            'format': fmt,
        }

    except Exception as exc:
        logger.exception(f"[Report Task] Error generating report #{report_id}: {exc}")
        report.status = 'failed'
        report.error_message = str(exc)[:500]
        report.save(update_fields=['status', 'error_message'])

        if report.generated_by:
            Notification.objects.create(
                organization=report.organization,
                user=report.generated_by,
                title="Report Generation Failed",
                description=f"Failed to generate {report.title}: {str(exc)[:120]}",
                notification_type='error',
                category='reporting',
                status='unread',
                action_link='/reports',
                metadata={'report_id': report.id, 'error': str(exc)}
            )
        raise exc
