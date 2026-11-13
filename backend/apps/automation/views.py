from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import resolve_user_organization
from apps.social_accounts.models import SocialAccount
from .models import AutomationLog, AutomationRule
from .serializers import AutomationLogSerializer, AutomationRuleSerializer


def _validate_org_account(org, raw_account_id):
    if raw_account_id in (None, '', 'all', 'ALL'):
        return None
    try:
        acc_id = int(raw_account_id)
    except (TypeError, ValueError):
        raise ValueError('Invalid account identifier.')
    acc = SocialAccount.objects.filter(pk=acc_id, organization=org).first()
    if not acc:
        raise LookupError('Social account not found for this organization.')
    return acc


class AutomationRuleListView(views.APIView):
    """GET / POST /api/automation/rules/ scoped to organization."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        category = (request.query_params.get('category') or '').strip()
        rules = (
            AutomationRule.objects.filter(organization=org)
            .select_related('account')
            .prefetch_related('logs')
            .order_by('-created_at')
        )
        if category and category != 'All Triggers':
            rules = rules.filter(category__icontains=category)
        return Response(AutomationRuleSerializer(rules, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = resolve_user_organization(request.user)
        data = request.data.copy()
        raw_account = data.get('account')
        try:
            account_obj = _validate_org_account(org, raw_account)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except LookupError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_404_NOT_FOUND)

        if raw_account in ('', 'all', 'ALL'):
            data['account'] = None

        serializer = AutomationRuleSerializer(data=data)
        if serializer.is_valid():
            rule = serializer.save(organization=org, account=account_obj)
            return Response(AutomationRuleSerializer(rule).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AutomationRuleDetailView(views.APIView):
    """GET / PATCH / DELETE /api/automation/rules/<int:pk>/ scoped to organization."""
    permission_classes = [permissions.IsAuthenticated]

    def _get_rule(self, org, pk):
        return AutomationRule.objects.filter(pk=pk, organization=org).select_related('account').first()

    def get(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = self._get_rule(org, pk)
        if not rule:
            return Response({'error': 'Rule not found'}, status=status.HTTP_404_NOT_FOUND)
        return Response(AutomationRuleSerializer(rule).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = self._get_rule(org, pk)
        if not rule:
            return Response({'error': 'Rule not found'}, status=status.HTTP_404_NOT_FOUND)

        data = request.data.copy()
        if 'account' in data:
            try:
                acc_obj = _validate_org_account(org, data.get('account'))
            except ValueError as exc:
                return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            except LookupError as exc:
                return Response({'error': str(exc)}, status=status.HTTP_404_NOT_FOUND)
            data['account'] = acc_obj.id if acc_obj else None

        serializer = AutomationRuleSerializer(rule, data=data, partial=True)
        if serializer.is_valid():
            updated = serializer.save()
            return Response(AutomationRuleSerializer(updated).data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = self._get_rule(org, pk)
        if not rule:
            return Response({'error': 'Rule not found'}, status=status.HTTP_404_NOT_FOUND)
        rule.delete()
        return Response({'success': True, 'message': 'Rule deleted successfully'}, status=status.HTTP_200_OK)


class ToggleAutomationRuleView(views.APIView):
    """POST /api/automation/rules/<int:pk>/toggle/ -> toggles active/paused state cleanly."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = AutomationRule.objects.filter(pk=pk, organization=org).first()
        if not rule:
            return Response({'error': 'Rule not found'}, status=status.HTTP_404_NOT_FOUND)

        rule.is_active = not rule.is_active
        rule.status = 'active' if rule.is_active else 'paused'
        rule.save()
        return Response({
            'id': rule.id,
            'name': rule.name,
            'is_active': rule.is_active,
            'status': rule.status,
            'message': f"Rule '{rule.name}' is now {'active' if rule.is_active else 'paused'}.",
        }, status=status.HTTP_200_OK)


class AutomationLogListView(views.APIView):
    """GET /api/automation/logs/ -> recent automation execution logs for organization."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        qs = (
            AutomationLog.objects.filter(organization=org)
            .select_related('automation_rule', 'account', 'comment')
            .order_by('-executed_at')
        )
        rule_id = request.query_params.get('rule')
        if rule_id and str(rule_id).isdigit():
            qs = qs.filter(automation_rule_id=int(rule_id))
        acc_id = request.query_params.get('account')
        if acc_id and str(acc_id).isdigit():
            qs = qs.filter(account_id=int(acc_id))
        log_status = (request.query_params.get('status') or '').strip().lower()
        if log_status and log_status != 'all':
            qs = qs.filter(status=log_status)

        return Response(AutomationLogSerializer(qs[:50], many=True).data, status=status.HTTP_200_OK)
