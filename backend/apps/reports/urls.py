from django.urls import path
from .views import ReportListView, ExportReportView

urlpatterns = [
    path('', ReportListView.as_view(), name='reports_list'),
    path('export/', ExportReportView.as_view(), name='reports_export'),
]
