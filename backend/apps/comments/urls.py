from django.urls import path
from .views import (
    AISuggestionApproveAllView,
    AISuggestionApproveView,
    AISuggestionDetailView,
    AISuggestionGenerateBatchView,
    AISuggestionListView,
    AISuggestionRejectView,
    CommentListView,
    CommentSuggestReplyView,
    CommentSyncView,
    DeleteCommentView,
    HideCommentView,
    MetaCommentWebhookView,
    ReplyCommentView,
)

urlpatterns = [
    path('', CommentListView.as_view(), name='comment_list'),
    path('sync/', CommentSyncView.as_view(), name='comment_sync'),
    path('webhook/meta/', MetaCommentWebhookView.as_view(), name='comment_webhook_meta'),
    path('ai-suggestions/', AISuggestionListView.as_view(), name='ai_suggestion_list'),
    path('ai-suggestions/generate/', AISuggestionGenerateBatchView.as_view(), name='ai_suggestion_generate'),
    path('ai-suggestions/approve-all/', AISuggestionApproveAllView.as_view(), name='ai_suggestion_approve_all'),
    path('ai-suggestions/<int:pk>/', AISuggestionDetailView.as_view(), name='ai_suggestion_detail'),
    path('ai-suggestions/<int:pk>/approve/', AISuggestionApproveView.as_view(), name='ai_suggestion_approve'),
    path('ai-suggestions/<int:pk>/reject/', AISuggestionRejectView.as_view(), name='ai_suggestion_reject'),
    path('<int:pk>/', DeleteCommentView.as_view(), name='comment_detail_delete'),
    path('<int:pk>/reply/', ReplyCommentView.as_view(), name='comment_reply'),
    path('<int:pk>/hide/', HideCommentView.as_view(), name='comment_hide'),
    path('<int:pk>/delete/', DeleteCommentView.as_view(), name='comment_delete'),
    path('<int:pk>/suggest-reply/', CommentSuggestReplyView.as_view(), name='comment_suggest_reply'),
]
