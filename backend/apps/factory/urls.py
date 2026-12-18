from django.urls import path

from .views import (
    ContentLessonDetailView,
    ContentLessonsView,
    PipelineEditVideoView,
    PipelineGenerateScriptView,
    PipelineItemDetailView,
    PipelineItemListView,
    PipelineQCView,
    PipelineSubmitApprovalView,
    ProVideoDetailView,
    ProVideoListCreateView,
    TrendRadarView,
    TrendTopicActionView,
    VideoProvidersView,
    VoiceSampleScriptsView,
    WeeklyLearningLoopView,
)

urlpatterns = [
    path('trends/', TrendRadarView.as_view(), name='factory_trends'),
    path('trends/<int:pk>/<str:action>/', TrendTopicActionView.as_view(), name='factory_trend_action'),
    path('items/', PipelineItemListView.as_view(), name='factory_items'),
    path('items/<int:pk>/', PipelineItemDetailView.as_view(), name='factory_item_detail'),
    path('items/<int:pk>/generate-script/', PipelineGenerateScriptView.as_view(), name='factory_generate_script'),
    path('items/<int:pk>/edit/', PipelineEditVideoView.as_view(), name='factory_edit_video'),
    path('items/<int:pk>/qc/', PipelineQCView.as_view(), name='factory_qc'),
    path('items/<int:pk>/submit-approval/', PipelineSubmitApprovalView.as_view(), name='factory_submit_approval'),
    path('lessons/', ContentLessonsView.as_view(), name='factory_lessons'),
    path('lessons/<int:pk>/', ContentLessonDetailView.as_view(), name='factory_lesson_detail'),
    path('weekly-loop/', WeeklyLearningLoopView.as_view(), name='factory_weekly_loop'),
    path('voice-samples/', VoiceSampleScriptsView.as_view(), name='factory_voice_samples'),
    path('providers/', VideoProvidersView.as_view(), name='factory_video_providers'),
    path('videos/', ProVideoListCreateView.as_view(), name='factory_videos'),
    path('videos/<int:pk>/', ProVideoDetailView.as_view(), name='factory_video_detail'),
]
