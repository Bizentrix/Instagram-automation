from django.urls import path
from .views import (
    AutomationLogListView,
    AutomationRuleDetailView,
    AutomationRuleListView,
    ToggleAutomationRuleView,
)

urlpatterns = [
    path('rules/', AutomationRuleListView.as_view(), name='automation_rules_list'),
    path('rules/<int:pk>/', AutomationRuleDetailView.as_view(), name='automation_rule_detail'),
    path('rules/<int:pk>/toggle/', ToggleAutomationRuleView.as_view(), name='automation_rule_toggle'),
    path('logs/', AutomationLogListView.as_view(), name='automation_logs_list'),
]
