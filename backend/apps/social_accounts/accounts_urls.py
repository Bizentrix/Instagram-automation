from django.urls import path
from .views import (
    SocialAccountListView,
    MetaConnectUrlView,
    MetaCallbackView,
    DisconnectAccountView,
    ReconnectAccountView,
    SyncAccountView,
    AccountOverviewView,
)

urlpatterns = [
    path('', SocialAccountListView.as_view(), name='accounts_list'),
    path('connect/meta/', MetaConnectUrlView.as_view(), name='accounts_connect_meta'),
    path('callback/meta/', MetaCallbackView.as_view(), name='accounts_callback_meta'),
    path('<int:pk>/disconnect/', DisconnectAccountView.as_view(), name='accounts_disconnect'),
    path('<int:pk>/reconnect/', ReconnectAccountView.as_view(), name='accounts_reconnect'),
    path('<int:pk>/sync/', SyncAccountView.as_view(), name='accounts_sync'),
    path('<int:pk>/overview/', AccountOverviewView.as_view(), name='accounts_overview'),
]
