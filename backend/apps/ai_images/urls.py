from django.urls import path

from .views import (AutopilotView, BrandKitView, GenerateView, MakeVideoView, MarkPostedView, NewsListView,
                    SetDetailView, SetListView)

urlpatterns = [
    path('brand/', BrandKitView.as_view(), name='ai_images_brand'),
    path('autopilot/', AutopilotView.as_view(), name='ai_images_autopilot'),
    path('news/', NewsListView.as_view(), name='ai_images_news'),
    path('generate/', GenerateView.as_view(), name='ai_images_generate'),
    path('sets/', SetListView.as_view(), name='ai_images_sets'),
    path('sets/<int:pk>/', SetDetailView.as_view(), name='ai_images_set_detail'),
    path('sets/<int:pk>/posted/', MarkPostedView.as_view(), name='ai_images_set_posted'),
    path('sets/<int:pk>/make-video/', MakeVideoView.as_view(), name='ai_images_set_make_video'),
]
