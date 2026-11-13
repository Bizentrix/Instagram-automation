from django.urls import path
from .views import MediaAssetListView, MediaAssetDetailView, PostListView

urlpatterns = [
    path('media/', MediaAssetListView.as_view(), name='media_list'),
    path('media/<int:pk>/', MediaAssetDetailView.as_view(), name='media_detail'),
    path('posts/', PostListView.as_view(), name='posts_list'),
]
