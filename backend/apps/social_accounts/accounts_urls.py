from django.urls import path
from .views import (
    SocialAccountListView,
    MetaConnectUrlView,
    MetaCallbackView,
    DisconnectAccountView,
    ReconnectAccountView,
    SyncAccountView,
    AccountOverviewView,
    AccountMediaView,
    AccountMediaDeleteView,
    AccountMediaInsightsView,
    AccountAudioSearchView,
    AccountLocationSearchView, AccountUserLookupView,
)

urlpatterns = [
    path('', SocialAccountListView.as_view(), name='accounts_list'),
    path('connect/meta/', MetaConnectUrlView.as_view(), name='accounts_connect_meta'),
    path('callback/meta/', MetaCallbackView.as_view(), name='accounts_callback_meta'),
    path('<int:pk>/disconnect/', DisconnectAccountView.as_view(), name='accounts_disconnect'),
    path('<int:pk>/reconnect/', ReconnectAccountView.as_view(), name='accounts_reconnect'),
    path('<int:pk>/sync/', SyncAccountView.as_view(), name='accounts_sync'),
    path('<int:pk>/overview/', AccountOverviewView.as_view(), name='accounts_overview'),
    path('<int:pk>/media/', AccountMediaView.as_view(), name='accounts_media'),
    path('<int:pk>/users/lookup/', AccountUserLookupView.as_view(), name='accounts_user_lookup'),
    path('<int:pk>/locations/', AccountLocationSearchView.as_view(), name='accounts_locations'),
    path('<int:pk>/audio/', AccountAudioSearchView.as_view(), name='accounts_audio'),
    path('<int:pk>/media/insights/', AccountMediaInsightsView.as_view(), name='accounts_media_insights'),
    path('<int:pk>/media/<str:media_id>/', AccountMediaDeleteView.as_view(), name='accounts_media_delete'),
]
