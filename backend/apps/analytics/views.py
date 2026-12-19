import csv
import io

from django.http import HttpResponse
from openpyxl import Workbook
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import resolve_user_organization
from apps.accounts.security_utils import sanitize_spreadsheet_cell
from apps.content.models import Post
from apps.scheduling.models import ScheduledPost
from apps.social_accounts.models import SocialAccount
from apps.social_accounts.serializers import SocialAccountSerializer
from .analytics_service import build_analytics_payload
from .best_time_service import compute_best_times_for_account
from .tasks import sync_all_insights_task, sync_audience_activity_for_account


def _parse_analytics_filters(request, org):
    account_param = request.query_params.get('account') or request.query_params.get('account_id')
    if account_param and str(account_param).lower() != 'all':
        if not str(account_param).isdigit() or not SocialAccount.objects.filter(pk=account_param, organization=org).exists():
            return None, Response({'error': 'Account not found for your organization.'}, status=status.HTTP_404_NOT_FOUND)

    return {
        'range_key': request.query_params.get('range') or '7d',
        'start_str': request.query_params.get('start'),
        'end_str': request.query_params.get('end'),
        'account_id': account_param,
        'platform': request.query_params.get('platform'),
        'tag': request.query_params.get('tag') or '',
    }, None


class DashboardAnalyticsView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        filters, err_resp = _parse_analytics_filters(request, org)
        if err_resp:
            return err_resp

        payload = build_analytics_payload(org, **filters)
        accounts_count = SocialAccount.objects.filter(organization=org, is_active=True).exclude(status='disconnected').count()
        posts_count = Post.objects.filter(organization=org).count()
        scheduled_count = ScheduledPost.objects.filter(organization=org, status='queued').count()

        return Response({
            'kpis': {
                'active_accounts': accounts_count,
                'total_followers': payload['kpis']['combined_followers'],
                'follower_growth': payload['kpis']['followers_change_pct'],
                'total_posts': posts_count,
                'queued_posts': scheduled_count,
                'avg_engagement_rate': f"{payload['post_totals']['engagement_rate']:.2f}%",
                'engagement_growth': payload['post_totals']['engagement_delta'],
            },
            'summary_cards': payload['summary_cards'],
            'chart_data': payload['timeline_data'],
        })


class BestTimeAnalyticsView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def _build_response_payload(self, org, account, accounts_qs, tz_name=None):
        accounts_list = SocialAccountSerializer(accounts_qs, many=True).data
        if not account:
            return {
                'has_data': False,
                'source': 'none',
                'sample_size': 0,
                'confidence_score': None,
                'uplift_pct': None,
                'heatmap': [],
                'top_slots': [],
                'best_day': None,
                'peak_time_slot': None,
                'secondary_sweetspot': None,
                'peak_label': 'No connected channel selected',
                'platform_summary': {},
                'accounts': accounts_list,
            }
        data = compute_best_times_for_account(account, tz_name=tz_name)
        data['accounts'] = accounts_list
        return data

    def get(self, request):
        org = resolve_user_organization(request.user)
        account_id = request.query_params.get('account') or request.query_params.get('account_id')
        tz_name = (request.query_params.get('tz') or request.query_params.get('timezone') or '').strip() or None

        qs = (
            SocialAccount.objects.filter(organization=org, is_active=True)
            .exclude(status='disconnected')
            .order_by('-created_at')
        )
        if account_id:
            if not str(account_id).isdigit():
                return Response({'error': 'Account not found for your organization.'}, status=status.HTTP_404_NOT_FOUND)
            account = qs.filter(pk=int(account_id)).first()
            if not account:
                return Response({'error': 'Account not found for your organization.'}, status=status.HTTP_404_NOT_FOUND)
        else:
            account = qs.first()

        return Response(self._build_response_payload(org, account, qs, tz_name=tz_name))

    def post(self, request):
        org = resolve_user_organization(request.user)
        account_id = request.data.get('account') or request.data.get('account_id') or request.query_params.get('account')
        tz_name = (request.data.get('tz') or request.data.get('timezone') or '').strip() or None

        qs = (
            SocialAccount.objects.filter(organization=org, is_active=True)
            .exclude(status='disconnected')
            .order_by('-created_at')
        )
        if account_id:
            if not str(account_id).isdigit():
                return Response({'error': 'Account not found for your organization.'}, status=status.HTTP_404_NOT_FOUND)
            account = qs.filter(pk=int(account_id)).first()
            if not account:
                return Response({'error': 'Account not found for your organization.'}, status=status.HTTP_404_NOT_FOUND)
            sync_res = sync_audience_activity_for_account(account)
        else:
            account = qs.first()
            sync_res = [sync_audience_activity_for_account(acc) for acc in qs]

        payload = self._build_response_payload(org, account, qs, tz_name=tz_name)
        payload['sync_result'] = sync_res
        return Response(payload)


class AnalyticsSummaryView(views.APIView):
    """GET /api/analytics/summary/ -> Summary cards with % change vs previous period."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        filters, err_resp = _parse_analytics_filters(request, org)
        if err_resp:
            return err_resp
        payload = build_analytics_payload(org, **filters)
        return Response({
            'filters': payload['filters'],
            'available_tags': payload['available_tags'],
            'connected_accounts_count': payload['connected_accounts_count'],
            'summary_cards': payload['summary_cards'],
            'post_totals': payload['post_totals'],
            'kpis': payload['kpis'],
            'demographics_data': payload['demographics_data'],
            'top_cities': payload['top_cities'],
        })


class AudienceGrowthView(views.APIView):
    """GET /api/analytics/growth/ -> Net follower trajectory from AccountInsightSnapshot."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        filters, err_resp = _parse_analytics_filters(request, org)
        if err_resp:
            return err_resp
        payload = build_analytics_payload(org, **filters)
        return Response({
            'filters': payload['filters'],
            'kpis': payload['kpis'],
            'growth_data': payload['growth_data'],
            'demographics_data': payload['demographics_data'],
            'top_cities': payload['top_cities'],
        })


class TopPostsAnalyticsView(views.APIView):
    """GET /api/analytics/top-posts/ -> Ranked Top Posts with real @handle."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        filters, err_resp = _parse_analytics_filters(request, org)
        if err_resp:
            return err_resp
        payload = build_analytics_payload(org, **filters)
        return Response({
            'filters': payload['filters'],
            'top_posts': payload['top_posts'],
        })


class PostAnalyticsView(views.APIView):
    """GET /api/analytics/posts/ -> Filtered Post Analytics KPIs, timeline, format breakdown & leaderboard."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        filters, err_resp = _parse_analytics_filters(request, org)
        if err_resp:
            return err_resp
        payload = build_analytics_payload(org, **filters)
        return Response({
            'filters': payload['filters'],
            'available_tags': payload['available_tags'],
            'post_totals': payload['post_totals'],
            'timeline_data': payload['timeline_data'],
            'format_breakdown': payload['format_breakdown'],
            'leaderboard': payload['leaderboard'],
        })


class AccountAnalyticsView(views.APIView):
    """GET /api/analytics/accounts/ -> Complete filtered Insights & Account Analytics payload."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        filters, err_resp = _parse_analytics_filters(request, org)
        if err_resp:
            return err_resp
        return Response(build_analytics_payload(org, **filters))


class AnalyticsSyncView(views.APIView):
    """POST /api/analytics/sync/ -> Trigger Meta account + post + audience insights sync on demand."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        account_id = request.data.get('account') or request.data.get('account_id')
        if account_id and str(account_id).lower() != 'all':
            if not str(account_id).isdigit() or not SocialAccount.objects.filter(pk=int(account_id), organization=org).exists():
                return Response({'error': 'Account not found for your organization.'}, status=status.HTTP_404_NOT_FOUND)
            account_id = int(account_id)
        else:
            account_id = None

        sync_summary = sync_all_insights_task(account_id=account_id, organization_id=org.id)
        return Response({'success': True, **sync_summary})


def build_analytics_export_bytes(org, filters: dict, file_format: str = 'csv'):
    """Shared export builder used by `/api/analytics/export/` (CSV or XLSX)."""
    payload = build_analytics_payload(org, **filters)
    fmt = (file_format or 'csv').strip().lower()
    fmeta = payload['filters']

    def _row(cells):
        return [sanitize_spreadsheet_cell(v) for v in cells]

    if fmt in ('xlsx', 'excel'):
        wb = Workbook()
        ws_sum = wb.active
        ws_sum.title = 'Summary'
        ws_sum.append(_row(['SocialSync Analytics Export']))
        ws_sum.append(_row(['Organization', org.name]))
        ws_sum.append(_row(['Range', fmeta['range_label']]))
        ws_sum.append(_row(['Start Date', fmeta['start_date']]))
        ws_sum.append(_row(['End Date', fmeta['end_date']]))
        ws_sum.append(_row(['Channel Filter', fmeta['account']]))
        ws_sum.append(_row(['Tag Filter', fmeta['tag'] or 'All Tags']))
        ws_sum.append([])
        ws_sum.append(['Metric', 'Current Value', 'Previous Value', '% Change'])
        for c in payload['summary_cards']:
            ws_sum.append(_row([c['label'], c.get('display_value', c['value']), c.get('previous', 0), c['delta']]))

        ws_posts = wb.create_sheet('Top Posts')
        ws_posts.append(['Handle', 'Platform', 'Title', 'Type', 'Date', 'Reach', 'Impressions', 'Likes', 'Comments', 'Saves', 'Shares', 'Video Views', 'Eng Rate'])
        for p in payload['leaderboard']:
            ws_posts.append(_row([
                p['account_handle'], p['platform'], p['title'], p['post_type'], p['date'],
                p['reach'], p['impressions'], p['likes'], p['comments'], p['saves'],
                p['shares'], p['video_views'], p['rate'],
            ]))

        ws_growth = wb.create_sheet('Audience Growth')
        ws_growth.append(['Date', 'Followers', 'Followers Delta', 'Profile Visits'])
        for g in payload['growth_data']:
            ws_growth.append([g['date'], g['followers'], g['followers_delta'], g['profile_visits']])

        buf = io.BytesIO()
        wb.save(buf)
        return (
            buf.getvalue(),
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            f"socialsync-analytics-{fmeta['range']}.xlsx",
        )

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_row(['SocialSync Analytics Export']))
    writer.writerow(_row(['Organization', org.name]))
    writer.writerow(_row(['Date Range', f"{fmeta['range_label']} ({fmeta['start_date']} to {fmeta['end_date']})"]))
    writer.writerow(_row(['Channel Filter', fmeta['account']]))
    writer.writerow(_row(['Tag Filter', fmeta['tag'] or 'All Tags']))
    writer.writerow([])
    writer.writerow(['Summary Metric', 'Current Value', 'Previous Period', '% Change'])
    for c in payload['summary_cards']:
        writer.writerow(_row([c['label'], c.get('display_value', c['value']), c.get('previous', 0), c['delta']]))
    writer.writerow([])
    writer.writerow(['Top Posts'])
    writer.writerow(['Handle', 'Platform', 'Title', 'Date', 'Reach', 'Impressions', 'Likes', 'Comments', 'Saves', 'Shares', 'Eng Rate'])
    for p in payload['leaderboard']:
        writer.writerow(_row([
            p['account_handle'], p['platform'], p['title'], p['date'],
            p['reach'], p['impressions'], p['likes'], p['comments'],
            p['saves'], p['shares'], p['rate'],
        ]))
    writer.writerow([])
    writer.writerow(['Audience Growth'])
    writer.writerow(['Date', 'Followers', 'Net Change', 'Profile Visits'])
    for g in payload['growth_data']:
        writer.writerow([g['date'], g['followers'], g['followers_delta'], g['profile_visits']])

    return (
        out.getvalue().encode('utf-8'),
        'text/csv; charset=utf-8',
        f"socialsync-analytics-{fmeta['range']}.csv",
    )


class AnalyticsExportView(views.APIView):
    """GET /api/analytics/export/?format=csv|xlsx&range=...&account=...&tag=..."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        filters, err_resp = _parse_analytics_filters(request, org)
        if err_resp:
            return err_resp

        file_format = request.query_params.get('export_format') or request.query_params.get('format') or 'csv'
        content, content_type, filename = build_analytics_export_bytes(org, filters, file_format=file_format)
        resp = HttpResponse(content, content_type=content_type)
        resp['Content-Disposition'] = f'attachment; filename="{filename}"'
        return resp
