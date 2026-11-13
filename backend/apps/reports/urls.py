from django.urls import path
from .views import (
    ReportListView,
    ReportDetailView,
    ReportDownloadView,
    ExportReportView,
)

urlpatterns = [
    path('', ReportListView.as_view(), name='reports_list'),
    path('export/', ExportReportView.as_view(), name='reports_export'),
    path('<int:pk>/', ReportDetailView.as_view(), name='reports_detail'),
    path('<int:pk>/download/', ReportDownloadView.as_view(), name='reports_download'),
]
