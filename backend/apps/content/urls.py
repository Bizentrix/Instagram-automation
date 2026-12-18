from django.urls import path
from .views import MediaAssetListView, MediaAssetDetailView, PostListView
from .google_photos_views import (
    GooglePhotosCallbackView,
    GooglePhotosConnectView,
    GooglePhotosDisconnectView,
    GooglePhotosSessionCreateView,
    GooglePhotosSessionDetailView,
    GooglePhotosSessionImportView,
    GooglePhotosStatusView,
)

urlpatterns = [
    path('media/', MediaAssetListView.as_view(), name='media_list'),
    path('media/<int:pk>/', MediaAssetDetailView.as_view(), name='media_detail'),
    path('posts/', PostListView.as_view(), name='posts_list'),
    path('google-photos/status/', GooglePhotosStatusView.as_view(), name='google_photos_status'),
    path('google-photos/connect/', GooglePhotosConnectView.as_view(), name='google_photos_connect'),
    path('google-photos/callback/', GooglePhotosCallbackView.as_view(), name='google_photos_callback'),
    path('google-photos/disconnect/', GooglePhotosDisconnectView.as_view(), name='google_photos_disconnect'),
    path('google-photos/sessions/', GooglePhotosSessionCreateView.as_view(), name='google_photos_session_create'),
    path('google-photos/sessions/<str:session_id>/', GooglePhotosSessionDetailView.as_view(), name='google_photos_session_detail'),
    path('google-photos/sessions/<str:session_id>/import/', GooglePhotosSessionImportView.as_view(), name='google_photos_session_import'),
]
