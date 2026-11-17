from django.urls import path
from .views import (
    AutomationLogListView,
    AutomationRuleDetailView,
    AutomationRuleListView,
    ToggleAutomationRuleView,
    DMFlowListView,
    DMFlowDetailView,
    DMFlowTestView,
    DMFlowPostsView,
    DMFlowSetupView,
    DMFlowLinkRedirectView,
    DMFlowFileUploadView,
    DMFlowActivityView,
)

urlpatterns = [
    path('rules/', AutomationRuleListView.as_view(), name='automation_rules_list'),
    path('rules/<int:pk>/', AutomationRuleDetailView.as_view(), name='automation_rule_detail'),
    path('rules/<int:pk>/toggle/', ToggleAutomationRuleView.as_view(), name='automation_rule_toggle'),
    path('dm-flows/', DMFlowListView.as_view(), name='dm_flows'),
    path('dm-flows/setup/', DMFlowSetupView.as_view(), name='dm_flows_setup'),
    path('dm-flows/files/', DMFlowFileUploadView.as_view(), name='dm_flows_files'),
    path('dm-flows/posts/', DMFlowPostsView.as_view(), name='dm_flows_posts'),
    path('dm-flows/<int:pk>/', DMFlowDetailView.as_view(), name='dm_flow_detail'),
    path('dm-flows/<int:pk>/activity/', DMFlowActivityView.as_view(), name='dm_flow_activity'),
    path('dm-flows/<int:pk>/test/', DMFlowTestView.as_view(), name='dm_flow_test'),
    path('r/<str:token>/', DMFlowLinkRedirectView.as_view(), name='dm_flow_link'),
    path('logs/', AutomationLogListView.as_view(), name='automation_logs_list'),
]
