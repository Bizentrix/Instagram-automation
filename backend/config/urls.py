from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from apps.content.views import MediaAssetListView, MediaAssetDetailView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('apps.accounts.urls')),
    path('api/accounts/', include('apps.social_accounts.accounts_urls')),
    path('api/social/', include('apps.social_accounts.urls')),
    path('api/social-accounts/', include('apps.social_accounts.urls')),
    path('api/media/', MediaAssetListView.as_view(), name='api_media_root'),
    path('api/media/<int:pk>/', MediaAssetDetailView.as_view(), name='api_media_root_detail'),
    path('api/posts/', include('apps.content.posts_urls')),
    path('api/content/', include('apps.content.urls')),
    path('api/scheduling/', include('apps.scheduling.urls')),
    path('api/analytics/', include('apps.analytics.urls')),
    path('api/ai/', include('apps.ai_assistant.urls')),
    path('api/comments/', include('apps.comments.urls')),
    path('api/automation/', include('apps.automation.urls')),
    path('api/reports/', include('apps.reports.urls')),
    path('api/notifications/', include('apps.notifications.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
