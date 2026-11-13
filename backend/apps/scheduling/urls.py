from django.urls import path
from .views import (
    ScheduledPostListView,
    ScheduledPostDetailView,
    ChannelScheduleSlotView,
    CalendarFeedView,
)

urlpatterns = [
    path('', ScheduledPostListView.as_view(), name='scheduling_list'),
    path('<int:pk>/', ScheduledPostDetailView.as_view(), name='scheduling_detail'),
    path('slots/<int:account_id>/', ChannelScheduleSlotView.as_view(), name='channel_schedule_slots'),
    path('calendar/', CalendarFeedView.as_view(), name='scheduling_calendar'),
]
