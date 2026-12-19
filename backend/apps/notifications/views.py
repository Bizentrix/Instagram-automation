from django.db import models
from rest_framework import views, status, permissions
from rest_framework.response import Response

from apps.accounts.permissions import is_workspace_admin, member_account_ids, resolve_user_organization
from .models import Notification
from .serializers import NotificationSerializer


def _get_scoped_notifications(request):
    """Return a queryset of notifications scoped to the current user's organization."""
    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        org = resolve_user_organization(user)
        if org:
            if is_workspace_admin(user):
                return Notification.objects.filter(
                    models.Q(organization=org) | models.Q(user=user)
                ).select_related('account', 'organization', 'user')
            allowed_ids = member_account_ids(user) or []
            return Notification.objects.filter(
                models.Q(user=user) | models.Q(organization=org, account_id__in=allowed_ids)
            ).select_related('account', 'organization', 'user')
        return Notification.objects.filter(user=user).select_related('account', 'organization', 'user')

    # Never expose notifications to anonymous callers.
    return Notification.objects.none()


class NotificationListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        notifications = _get_scoped_notifications(request).order_by('-created_at')

        category = (request.query_params.get('category') or '').strip().lower()
        if category and category not in ('all', 'all alerts', ''):
            if category in ('publishing',):
                notifications = notifications.filter(category__iexact='publishing')
            elif category in ('health', 'account', 'account alerts', 'token health'):
                notifications = notifications.filter(category__in=['account', 'health'])
            elif category in ('ai', 'ai insights'):
                notifications = notifications.filter(category__iexact='ai')
            elif category in ('viral', 'milestone', 'milestones'):
                notifications = notifications.filter(category__in=['milestone', 'viral'])
            elif category in ('reporting', 'reports'):
                notifications = notifications.filter(category__iexact='reporting')
            else:
                notifications = notifications.filter(category__icontains=category)

        unread_param = request.query_params.get('unread')
        if unread_param in ('true', '1', True):
            notifications = notifications.filter(is_read=False)

        type_param = request.query_params.get('type')
        if type_param:
            notifications = notifications.filter(notification_type__iexact=type_param)

        # Base unread count for current scope (unfiltered by category)
        base_scope = _get_scoped_notifications(request)
        unread_count = base_scope.filter(is_read=False).count()

        return Response({
            'unread_count': unread_count,
            'results': NotificationSerializer(notifications, many=True).data,
        })

    def post(self, request):
        user = request.user
        org = resolve_user_organization(user)

        serializer = NotificationSerializer(data=request.data)
        if serializer.is_valid():
            account = serializer.validated_data.get('account')
            if account is not None and (org is None or account.organization_id != org.id):
                return Response({'account': ['Unknown account.']}, status=status.HTTP_400_BAD_REQUEST)
            # The owner and workspace always come from the caller, never from the request body.
            noti = serializer.save(user=user, organization=org)
            return Response(NotificationSerializer(noti).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class NotificationDetailView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, pk):
        qs = _get_scoped_notifications(request)
        noti = qs.filter(pk=pk).first()
        if not noti:
            return Response({'detail': 'Notification not found'}, status=status.HTTP_404_NOT_FOUND)
        if noti.user_id != request.user.id and not is_workspace_admin(request.user):
            return Response({'detail': 'Only the recipient or a workspace admin can modify this notification.'}, status=status.HTTP_403_FORBIDDEN)

        is_read = request.data.get('is_read')
        if is_read is not None:
            noti.is_read = str(is_read).strip().lower() in ('1', 'true', 'yes', 'on')
            noti.status = 'read' if noti.is_read else 'unread'
            noti.save(update_fields=['is_read', 'status'])

        return Response(NotificationSerializer(noti).data)

    def delete(self, request, pk):
        qs = _get_scoped_notifications(request)
        noti = qs.filter(pk=pk).first()
        if not noti:
            return Response({'detail': 'Notification not found'}, status=status.HTTP_404_NOT_FOUND)
        if noti.user_id != request.user.id and not is_workspace_admin(request.user):
            return Response({'detail': 'Only the recipient or a workspace admin can modify this notification.'}, status=status.HTTP_403_FORBIDDEN)

        noti.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MarkNotificationReadView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        qs = _get_scoped_notifications(request)
        noti = qs.filter(pk=pk).first()
        if not noti:
            return Response({'detail': 'Notification not found'}, status=status.HTTP_404_NOT_FOUND)
        if noti.user_id != request.user.id and not is_workspace_admin(request.user):
            return Response({'detail': 'Only the recipient or a workspace admin can modify this notification.'}, status=status.HTTP_403_FORBIDDEN)

        noti.is_read = True
        noti.status = 'read'
        noti.save(update_fields=['is_read', 'status'])
        return Response({'id': noti.id, 'is_read': True, 'status': 'read'})


class MarkAllReadView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        qs = _get_scoped_notifications(request).filter(is_read=False)
        updated_count = qs.update(is_read=True, status='read')
        return Response({
            'success': True,
            'updated': updated_count,
            'message': 'All notifications marked as read',
        })


class ClearAllNotificationsView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request):
        # Only the caller's own notifications: an admin sees the whole workspace's feed,
        # but "Clear all" must not wipe other members' notifications.
        qs = _get_scoped_notifications(request).filter(user=request.user)
        deleted_count, _ = qs.delete()
        return Response({
            'success': True,
            'deleted': deleted_count,
            'message': 'All notifications cleared',
        }, status=status.HTTP_200_OK)

    def post(self, request):
        return self.delete(request)
