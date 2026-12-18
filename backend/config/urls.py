from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import include, path, re_path
from django.views.static import serve as serve_static

from apps.content.views import AudioUploadView, InstagramSongPartView, MediaAssetCropView, MediaAssetDetailView, MediaAssetListView


def spa_index(request, *args, **kwargs):
    """Serve the built React app (frontend/dist/index.html) for every client-side route."""
    last_segment = request.path.rstrip('/').rsplit('/', 1)[-1]
    if '.' in last_segment:
        # A missing file (e.g. an old /assets/*.js after a rebuild) must be a 404, not the HTML page
        raise Http404('File not found.')
    index = settings.FRONTEND_DIST_DIR / 'index.html'
    if not index.is_file():
        raise Http404('Frontend not built. Run "npm run build" in frontend/ or use the Vite dev server.')
    return FileResponse(open(index, 'rb'), content_type='text/html')


urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/auth/', include('apps.accounts.urls')),
    path('api/accounts/', include('apps.social_accounts.accounts_urls')),
    path('api/social/', include('apps.social_accounts.urls')),
    path('api/social-accounts/', include('apps.social_accounts.urls')),
    path('api/media/', MediaAssetListView.as_view(), name='api_media_root'),
    path('api/media/audio/instagram/', InstagramSongPartView.as_view(), name='api_media_audio_instagram'),
    path('api/media/audio/', AudioUploadView.as_view(), name='api_media_audio'),
    path('api/media/<int:pk>/', MediaAssetDetailView.as_view(), name='api_media_root_detail'),
    path('api/media/<int:pk>/crop/', MediaAssetCropView.as_view(), name='api_media_crop'),
    path('api/posts/', include('apps.content.posts_urls')),
    path('api/content/', include('apps.content.urls')),
    path('api/scheduling/', include('apps.scheduling.urls')),
    path('api/analytics/', include('apps.analytics.urls')),
    path('api/ai/', include('apps.ai_assistant.urls')),
    path('api/comments/', include('apps.comments.urls')),
    path('api/automation/', include('apps.automation.urls')),
    path('api/reports/', include('apps.reports.urls')),
    path('api/notifications/', include('apps.notifications.urls')),
    path('api/ai-images/', include('apps.ai_images.urls')),
    path('api/factory/', include('apps.factory.urls')),
]

# Uploaded media (local storage). Meta downloads published images/videos from here.
if settings.DEBUG or settings.SERVE_MEDIA:
    urlpatterns += [re_path(r'^media/(?P<path>.*)$', serve_static, {'document_root': settings.MEDIA_ROOT})]

# Everything else that is not an API/admin/media/static path -> the React app
urlpatterns += [re_path(r'^(?!api/|admin/|media/|static/).*$', spa_index, name='spa')]
