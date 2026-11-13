from rest_framework import views, status, permissions
from rest_framework.response import Response
from django.contrib.auth.models import User
from .models import Notification
from .serializers import NotificationSerializer

class NotificationListView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        category = request.query_params.get('category')
        unread_only = request.query_params.get('unread')

        notifications = Notification.objects.all().order_by('-created_at')
        if category and category != 'All Alerts':
            cat_map = {
                'Publishing': 'publishing',
                'Account Alerts': 'account',
                'AI Insights': 'ai',
                'Milestones': 'milestone'
            }
            db_cat = cat_map.get(category, category.lower())
            notifications = notifications.filter(category__icontains=db_cat)

        if unread_only == 'true':
            notifications = notifications.filter(is_read=False)

        unread_count = Notification.objects.filter(is_read=False).count()

        return Response({
            'unread_count': unread_count,
            'results': NotificationSerializer(notifications, many=True).data
        })

    def post(self, request):
        user = request.user if request.user.is_authenticated else User.objects.first()
        data = request.data.copy()
        data['user'] = user.id if user else None

        serializer = NotificationSerializer(data=data)
        if serializer.is_valid():
            noti = serializer.save()
            return Response(NotificationSerializer(noti).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class MarkNotificationReadView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request, pk):
        try:
            noti = Notification.objects.get(pk=pk)
            noti.is_read = True
            noti.save()
            return Response({'id': noti.id, 'is_read': True})
        except Notification.DoesNotExist:
            return Response({'error': 'Notification not found'}, status=status.HTTP_404_NOT_FOUND)

class MarkAllReadView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        Notification.objects.filter(is_read=False).update(is_read=True)
        return Response({'success': True, 'message': 'All notifications marked as read'})

