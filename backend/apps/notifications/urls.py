from django.urls import path
from .views import (
    NotificationListView,
    NotificationDetailView,
    MarkNotificationReadView,
    MarkAllReadView,
    ClearAllNotificationsView,
)

urlpatterns = [
    path('', NotificationListView.as_view(), name='notifications_list'),
    path('<int:pk>/', NotificationDetailView.as_view(), name='notifications_detail'),
    path('<int:pk>/read/', MarkNotificationReadView.as_view(), name='notifications_read'),
    path('mark-all-read/', MarkAllReadView.as_view(), name='notifications_mark_all_read'),
    path('clear-all/', ClearAllNotificationsView.as_view(), name='notifications_clear_all'),
]
