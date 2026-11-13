from django.urls import path

from apps.scheduling.views import CalendarFeedView
from .views import PostDetailView, PostListView

urlpatterns = [
    path('', PostListView.as_view(), name='posts_root_list'),
    path('calendar/', CalendarFeedView.as_view(), name='posts_calendar'),
    path('<int:pk>/', PostDetailView.as_view(), name='posts_root_detail'),
]

