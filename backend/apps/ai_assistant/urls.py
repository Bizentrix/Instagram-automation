from django.urls import path
from .views import AICaptionView, AIReplyView, AIInsightsView, TopHashtagsView

urlpatterns = [
    path('caption/', AICaptionView.as_view(), name='ai_caption'),
    path('reply/', AIReplyView.as_view(), name='ai_reply'),
    path('insights/', AIInsightsView.as_view(), name='ai_insights'),
    path('hashtags/', TopHashtagsView.as_view(), name='ai_top_hashtags'),
]
