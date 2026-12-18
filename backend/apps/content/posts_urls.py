from django.urls import path

from apps.scheduling.views import CalendarFeedView
from .views import (
    PostApprovalQueueView,
    PostApproveView,
    PostDetailView,
    PostListView,
    PostRejectView,
    PostSubmitApprovalView,
)

urlpatterns = [
    path('', PostListView.as_view(), name='posts_root_list'),
    path('approvals/', PostApprovalQueueView.as_view(), name='posts_approvals'),
    path('calendar/', CalendarFeedView.as_view(), name='posts_calendar'),
    path('<int:pk>/', PostDetailView.as_view(), name='posts_root_detail'),
    path('<int:pk>/submit-approval/', PostSubmitApprovalView.as_view(), name='posts_submit_approval'),
    path('<int:pk>/approve/', PostApproveView.as_view(), name='posts_approve'),
    path('<int:pk>/reject/', PostRejectView.as_view(), name='posts_reject'),
]

