from django.urls import path
from .views import (
    AccountAnalyticsView,
    AnalyticsExportView,
    AnalyticsSummaryView,
    AnalyticsSyncView,
    AudienceGrowthView,
    BestTimeAnalyticsView,
    DashboardAnalyticsView,
    PostAnalyticsView,
    TopPostsAnalyticsView,
)

urlpatterns = [
    path('dashboard/', DashboardAnalyticsView.as_view(), name='analytics_dashboard'),
    path('summary/', AnalyticsSummaryView.as_view(), name='analytics_summary'),
    path('growth/', AudienceGrowthView.as_view(), name='analytics_growth'),
    path('top-posts/', TopPostsAnalyticsView.as_view(), name='analytics_top_posts'),
    path('best-time/', BestTimeAnalyticsView.as_view(), name='analytics_best_time'),
    path('posts/', PostAnalyticsView.as_view(), name='analytics_posts'),
    path('accounts/', AccountAnalyticsView.as_view(), name='analytics_accounts'),
    path('sync/', AnalyticsSyncView.as_view(), name='analytics_sync'),
    path('export/', AnalyticsExportView.as_view(), name='analytics_export'),
]
