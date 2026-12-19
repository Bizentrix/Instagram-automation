import os
import random
import uuid
from datetime import timedelta
from django.utils import timezone
from django.conf import settings
from rest_framework import views, status, permissions
from rest_framework.response import Response

from .models import SocialAccount, OAuthCredential, MetaOAuthSession, ChannelScheduleSlot
from .serializers import SocialAccountSerializer
from .redaction import scrub_secrets
from apps.accounts.models import Organization
from apps.accounts.permissions import IsWorkspaceAdmin, is_workspace_admin
from apps.accounts.permissions import resolve_user_organization
from apps.content.models import Post
from apps.notifications.models import Notification
from apps.comments.models import Comment
from apps.automation.models import AutomationRule
from apps.scheduling.models import ScheduledPost, PublishingHistory
from apps.scheduling.tasks import publish_scheduled_post_task
from .meta_service import (
    generate_state,
    get_meta_oauth_url,
    get_instagram_login_oauth_url,
    is_instagram_direct_configured,
    exchange_instagram_code_for_token,
    fetch_instagram_direct_profile,
    fetch_unified_instagram_accounts,
    get_instagram_unified_config_id,
    refresh_meta_access_token,
    seed_default_channel_slots,
    verify_state,
    is_meta_configured,
    exchange_code_for_token,
    fetch_meta_user_accounts,
    lookup_instagram_profile_live,
    get_live_meta_context,
    sync_connected_account,
    DEFAULT_PERMISSIONS,
    INSTAGRAM_SCOPES,
    FACEBOOK_SCOPES,
)
from .tasks import attempt_account_token_refresh
from .crypto import encrypt_token, decrypt_token
from .publish_service import publish_to_meta
from .demo_service import is_demo_mode, demo_raw_meta, DEMO_TOKEN, DEMO_SOURCE

# In-memory cache backed by MetaOAuthSession DB model
OAUTH_WIZARD_SESSIONS = {}


def _get_request_org(request):
    """Resolve authenticated user's organization strictly."""
    return resolve_user_organization(getattr(request, 'user', None))


def _sanitize_meta_data_for_storage(meta_data):
    """Strip access tokens before storing Meta discovery metadata in JSONField."""
    sanitized = {'facebook_pages': [], 'instagram_accounts': []}
    for fb in meta_data.get('facebook_pages', []):
        sanitized['facebook_pages'].append({k: v for k, v in fb.items() if k != 'access_token'})
    for ig in meta_data.get('instagram_accounts', []):
        sanitized['instagram_accounts'].append({k: v for k, v in ig.items() if k != 'access_token'})
    return sanitized


def _build_discovered_accounts(raw_meta, target_platform, active_ids=None, active_handles=None):
    """Normalize discovered Meta / Instagram Login accounts cleanly without exposing raw tokens."""
    active_ids = active_ids or set()
    active_handles = active_handles or set()
    accounts_list = []

    if target_platform == 'instagram':
        for item in raw_meta.get('instagram_accounts', []):
            clean_username = f"@{str(item.get('username', '')).lstrip('@')}"
            tier = (item.get('account_tier') or 'business').lower()
            accounts_list.append({
                'id': str(item['id']),
                'account_id': str(item['id']),
                'username': clean_username,
                'name': item.get('name') or clean_username,
                'display_name': item.get('name') or clean_username,
                'type': f"Instagram {tier.title()}",
                'account_tier': tier,
                'platform': 'instagram',
                'followers_count': int(item.get('followers_count') or 0),
                'follows_count': int(item.get('follows_count') or 0),
                'media_count': int(item.get('media_count') or 0),
                'posts_count': int(item.get('media_count') or 0),
                'category': item.get('category', ''),
                'biography': item.get('biography', ''),
                'avatar': item.get('profile_picture_url') or '',
                'profile_picture_url': item.get('profile_picture_url') or '',
                'linked_page': item.get('page_name', ''),
                'linked_page_name': item.get('page_name', ''),
                'page_id': item.get('page_id', ''),
                'connection_source': item.get('connection_source', 'meta_oauth'),
                'already_connected': str(item['id']) in active_ids or clean_username.lower() in active_handles,
            })
    elif target_platform == 'facebook':
        for item in raw_meta.get('facebook_pages', []):
            accounts_list.append({
                'id': str(item['id']),
                'account_id': str(item['id']),
                'username': item['name'],
                'name': item['name'],
                'display_name': item['name'],
                'type': 'Facebook Page',
                'account_tier': 'page',
                'platform': 'facebook',
                'followers_count': int(item.get('followers_count') or 0),
                'category': item.get('category', 'Facebook Page'),
                'avatar': item.get('profile_picture_url') or '',
                'profile_picture_url': item.get('profile_picture_url') or '',
                'connection_source': 'meta_oauth',
                'already_connected': str(item['id']) in active_ids or item['name'].lower() in active_handles,
            })
    return accounts_list


def _upsert_social_account(org, item, fallback_token='', expires_in=5184000):
    """Persist a SocialAccount scoped to org with Fernet-encrypted token and seed default schedule slots."""
    platform = (item.get('platform') or 'instagram').lower()
    raw_user = item.get('username') or item.get('name') or 'social_channel'
    clean_username = (
        f"@{raw_user.lstrip('@')}"
        if platform in ('instagram', 'threads', 'tiktok', 'bluesky', 'mastodon')
        else raw_user
    )
    account_id = str(item.get('id') or item.get('account_id') or item.get('external_id') or f"{platform}_{raw_user.lstrip('@').lower()}")
    display_name = item.get('display_name') or item.get('name') or raw_user.lstrip('@')
    avatar = item.get('profile_picture_url') or item.get('avatar') or ''
    followers = int(item.get('followers_count') or 0)
    follows = int(item.get('follows_count') or 0)
    media = int(item.get('media_count') or item.get('posts_count') or 0)
    category = item.get('category') or ''
    biography = item.get('biography') or item.get('bio') or ''
    linked_page_id = str(item.get('page_id') or item.get('linked_page_id') or '')
    linked_page_name = item.get('page_name') or item.get('linked_page') or ''
    is_verified = bool(item.get('is_verified', False))
    connection_source = item.get('connection_source') or 'meta_oauth'
    default_tier = 'page' if platform == 'facebook' else ('channel' if platform == 'youtube' else ('business' if platform == 'instagram' else 'profile'))
    account_tier = (item.get('account_tier') or default_tier).lower()
    default_mode = (
        'notification'
        if (platform not in ('instagram', 'facebook') or account_tier in ('personal', 'group') or connection_source == 'reminder_mode')
        else 'automatic'
    )
    publishing_mode = (item.get('publishing_mode') or default_mode).lower()
    account_tz = item.get('timezone') or 'UTC'
    token = item.get('access_token') or fallback_token
    # Facebook Page tokens derived from long-lived user tokens do not expire in Meta Graph API; set 1-year rolling expiry
    if platform == 'facebook' or account_tier == 'page':
        expires_at = timezone.now() + timedelta(days=365) if (token and publishing_mode == 'automatic') else None
    else:
        expires_at = timezone.now() + timedelta(seconds=int(expires_in or 5184000)) if (token and publishing_mode == 'automatic') else None
    enc_tok = encrypt_token(token) if (token and publishing_mode == 'automatic') else ''

    acc, _ = SocialAccount.objects.update_or_create(
        organization=org,
        platform=platform,
        account_id=account_id,
        defaults={
            'external_id': account_id,
            'username': clean_username,
            'display_name': display_name,
            'profile_picture_url': avatar,
            'followers_count': followers,
            'follows_count': follows,
            'media_count': media,
            'category': category,
            'biography': biography,
            'linked_page_id': linked_page_id,
            'linked_page_name': linked_page_name,
            'is_verified': is_verified,
            'connection_source': connection_source,
            'account_tier': account_tier,
            'publishing_mode': publishing_mode,
            'timezone': account_tz,
            'access_token': enc_tok,
            'token_expires_at': expires_at,
            'status': 'reminder' if publishing_mode == 'notification' else 'active',
            'is_active': True,
            'last_synced_at': timezone.now(),
        }
    )

    if enc_tok and publishing_mode == 'automatic':
        OAuthCredential.objects.update_or_create(
            social_account=acc,
            defaults={
                'organization': org,
                'access_token': enc_tok,
                'expires_at': expires_at,
                'scopes': INSTAGRAM_SCOPES if platform == 'instagram' else FACEBOOK_SCOPES,
            }
        )

    # Clear any stale token-expiry notifications for this channel upon successful connect/reconnect
    Notification.objects.filter(
        account=acc,
        category='accounts',
        is_read=False,
    ).update(is_read=True, status='read')

    seed_default_channel_slots(acc)
    return acc


def _get_org_accounts_queryset(org, include_disconnected=False):
    """Sync overdue expiry flags honestly and return organization-scoped channels."""
    now = timezone.now()
    SocialAccount.objects.filter(
        organization=org,
        publishing_mode='automatic',
        token_expires_at__lte=now,
    ).exclude(status__in=('expired', 'disconnected')).update(status='expired')

    qs = SocialAccount.objects.filter(organization=org).select_related('oauth_credential').prefetch_related('schedule_slots')
    if not include_disconnected:
        qs = qs.filter(is_active=True).exclude(status='disconnected')
    return qs.order_by('-created_at')


class SocialAccountListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = _get_request_org(request)
        include_disconnected = str(request.query_params.get('include_disconnected', '')).lower() in ('1', 'true', 'yes')
        accounts = _get_org_accounts_queryset(org, include_disconnected=include_disconnected)
        serializer = SocialAccountSerializer(accounts, many=True)
        return Response(serializer.data)

    def delete(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': IsWorkspaceAdmin.message}, status=status.HTTP_403_FORBIDDEN)
        org = _get_request_org(request)
        qs = SocialAccount.objects.filter(organization=org).exclude(status='disconnected')
        count = qs.count()
        qs.update(status='disconnected', is_active=False, access_token='', token_expires_at=None)
        OAuthCredential.objects.filter(organization=org).delete()
        MetaOAuthSession.objects.filter(organization=org).delete()
        return Response({
            'success': True,
            'message': f'All {count} social account(s) disconnected cleanly.',
            'all_accounts': [],
        }, status=status.HTTP_200_OK)


class MetaConnectUrlView(views.APIView):
    """GET /api/accounts/connect/meta/ -> return Meta OAuth URL scoped to user's organization."""
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def get(self, request):
        org = _get_request_org(request)
        platform = (request.query_params.get('platform') or 'all').lower().strip()
        if platform not in ('instagram', 'facebook', 'all'):
            platform = 'all'
        redirect_uri = request.query_params.get('redirect_uri') or None

        # Instagram button: log in directly with Instagram (no Facebook Page needed) when
        # INSTAGRAM_APP_ID / INSTAGRAM_APP_SECRET are set. Whatever account is logged in to
        # Instagram in the browser is connected automatically on return.
        if platform == 'instagram' and is_instagram_direct_configured():
            session_id = uuid.uuid4().hex
            MetaOAuthSession.objects.update_or_create(
                session_id=session_id,
                defaults={'organization': org, 'platform': 'instagram', 'mode': 'live', 'answers': {}, 'raw_meta_data': {}},
            )
            ig = get_instagram_login_oauth_url(
                redirect_uri=redirect_uri, user_id=request.user.id,
                custom_state=f"{session_id}:instagram:ig_direct",
            )
            return Response({
                **ig,
                'url': ig.get('oauth_url'),
                'auth_url': ig.get('oauth_url'),
                'auth_provider': 'instagram_login',
                'instagram_direct_configured': True,
            }, status=status.HTTP_200_OK)

        state = generate_state(platform=platform, user_id=request.user.id, org_id=org.id)
        info = get_meta_oauth_url(
            platform=platform,
            redirect_uri=redirect_uri,
            user_id=request.user.id,
            org_id=org.id,
            custom_state=state,
        )
        return Response({
            **info,
            'url': info.get('oauth_url'),
            'auth_url': info.get('oauth_url'),
            'auth_provider': 'meta_oauth',
            'instagram_direct_configured': is_instagram_direct_configured(),
        }, status=status.HTTP_200_OK)


class MetaCallbackView(views.APIView):
    """
    GET /api/accounts/callback/meta/ -> exchange code for short-lived token,
    then long-lived token, fetch Facebook Pages & linked Instagram Business accounts,
    and persist each as a SocialAccount scoped to the user's Organization.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        return self._handle(request)

    def post(self, request):
        return self._handle(request)

    def _resolve_org_from_callback(self, request, state):
        user_org = _get_request_org(request) if getattr(request, 'user', None) and request.user.is_authenticated else None
        state_platform = None
        session_id = None
        is_ig_direct = False

        if state and ':' in state:
            parts = state.split(':')
            session_id = parts[0]
            state_platform = parts[1] if len(parts) > 1 else None
            if len(parts) > 2 and parts[2] == 'ig_direct':
                is_ig_direct = True
            sess = MetaOAuthSession.objects.filter(session_id=session_id).select_related('organization').first()
            if sess and sess.organization:
                if sess.expires_at and sess.expires_at <= timezone.now():
                    return None, state_platform, session_id, is_ig_direct, 'OAuth session expired. Please restart connection.'
                if (not sess.expires_at) and sess.created_at and (timezone.now() - sess.created_at) > timedelta(minutes=30):
                    return None, state_platform, session_id, is_ig_direct, 'OAuth session expired. Please restart connection.'
                if user_org and user_org.id != sess.organization_id:
                    return None, state_platform, session_id, is_ig_direct, 'OAuth session belongs to a different organization.'
                # Single use: the first callback claims the session (it has no token yet).
                # A replayed state, even within the token's 60-day life, is refused.
                claimed = MetaOAuthSession.objects.filter(pk=sess.pk, user_access_token='').update(
                    user_access_token='enc::callback-claimed', updated_at=timezone.now())
                if not claimed:
                    return None, state_platform, session_id, is_ig_direct, 'This sign-in link was already used. Please restart the connection.'
                return sess.organization, state_platform, session_id, is_ig_direct, None
        elif state:
            parsed = verify_state(state)
            if parsed:
                state_platform = parsed.get('platform')
                org_id = parsed.get('org_id')
                if org_id:
                    org = Organization.objects.filter(id=org_id).first()
                    if user_org and org and user_org.id != org.id:
                        return None, state_platform, session_id, is_ig_direct, 'OAuth state organization mismatch.'
                    if org:
                        return org, state_platform, session_id, is_ig_direct, None

        if user_org:
            return user_org, state_platform, session_id, is_ig_direct, None
        return None, state_platform, session_id, is_ig_direct, 'Authentication or valid signed OAuth state is required.'

    def _handle(self, request):
        oauth_error = request.GET.get('error') or (request.data.get('error') if hasattr(request, 'data') else None)
        if oauth_error:
            err_msg = request.GET.get('error_description') or str(oauth_error)
            return Response({'success': False, 'error': err_msg}, status=status.HTTP_400_BAD_REQUEST)

        code = request.GET.get('code') or (request.data.get('code') if hasattr(request, 'data') else None)
        if code:
            code = str(code).split('#')[0].strip()
        state = request.GET.get('state') or (request.data.get('state') if hasattr(request, 'data') else '') or ''
        redirect_uri = request.GET.get('redirect_uri') or (request.data.get('redirect_uri') if hasattr(request, 'data') else None)
        preview_raw = request.GET.get('preview_only')
        if preview_raw is None and hasattr(request, 'data'):
            preview_raw = request.data.get('preview_only')
        preview_only = str(preview_raw).lower() in ('1', 'true', 'yes') or preview_raw is True

        org, state_platform, session_id, is_ig_direct, auth_err = self._resolve_org_from_callback(request, state)
        if auth_err or not org:
            return Response({'success': False, 'error': auth_err or 'Unauthorized OAuth callback.'}, status=status.HTTP_401_UNAUTHORIZED)

        if not code:
            return Response({'success': False, 'error': 'Missing Meta OAuth authorization code.'}, status=status.HTTP_400_BAD_REQUEST)

        if not (is_ig_direct and is_instagram_direct_configured()) and not is_meta_configured():
            return Response({'success': False, 'error': 'Meta App credentials (META_APP_ID / META_APP_SECRET) are not configured.'}, status=status.HTTP_400_BAD_REQUEST)

        req_platform = (request.GET.get('platform') or (request.data.get('platform') if hasattr(request, 'data') else '') or state_platform or 'all').lower()

        try:
            if is_ig_direct and is_instagram_direct_configured():
                long_token, expires_in = exchange_instagram_code_for_token(code, redirect_uri=redirect_uri)
                meta_data = fetch_instagram_direct_profile(long_token)
            else:
                long_token, expires_in = exchange_code_for_token(code, redirect_uri=redirect_uri)
                meta_data = None
                if req_platform == 'instagram' and get_instagram_unified_config_id():
                    try:
                        meta_data = fetch_unified_instagram_accounts(long_token)
                    except Exception:
                        meta_data = None
                    if meta_data and not meta_data.get('instagram_accounts'):
                        meta_data = None
                if meta_data is None:
                    meta_data = fetch_meta_user_accounts(long_token)
        except Exception as exc:
            return Response({'success': False, 'error': scrub_secrets(exc)}, status=status.HTTP_400_BAD_REQUEST)

        session_key = session_id or uuid.uuid4().hex
        sanitized_data = _sanitize_meta_data_for_storage(meta_data)
        MetaOAuthSession.objects.update_or_create(
            session_id=session_key,
            defaults={
                'organization': org,
                'platform': req_platform,
                'mode': 'live',
                'user_access_token': encrypt_token(long_token),
                'expires_at': timezone.now() + timedelta(seconds=int(expires_in or 5184000)),
                'raw_meta_data': sanitized_data,
            },
        )

        active_ids = set(SocialAccount.objects.filter(organization=org, is_active=True).exclude(status='disconnected').values_list('account_id', flat=True))
        active_handles = {h.lower() for h in SocialAccount.objects.filter(organization=org, is_active=True).exclude(status='disconnected').values_list('username', flat=True)}

        if preview_only:
            discovered = []
            if req_platform in ('all', 'instagram'):
                discovered.extend(_build_discovered_accounts(meta_data, 'instagram', active_ids=active_ids, active_handles=active_handles))
            if req_platform in ('all', 'facebook'):
                discovered.extend(_build_discovered_accounts(meta_data, 'facebook', active_ids=active_ids, active_handles=active_handles))
            if not discovered:
                return Response({
                    'success': False,
                    'no_accounts_found': True,
                    'session_id': session_key,
                    'error': 'Meta authenticated your login, but found 0 Facebook Pages or linked Instagram Business accounts.',
                    'help_text': 'Ensure you checked the Page and Instagram Business account permissions during Meta authorization.',
                }, status=status.HTTP_200_OK)
            return Response({
                'success': True,
                'pending_confirmation': True,
                'session_id': session_key,
                'platform': req_platform,
                'discovered_accounts': discovered,
                'all_accounts': SocialAccountSerializer(_get_org_accounts_queryset(org), many=True).data,
            }, status=status.HTTP_200_OK)

        # Save all discovered Facebook Pages and linked Instagram Business accounts for this org
        connected_objs = []
        fb_count = 0
        ig_count = 0
        # Connect only what the user asked for: Instagram button -> Instagram accounts, Facebook button -> Pages
        if req_platform == 'instagram':
            meta_data = {**meta_data, 'facebook_pages': []}
        elif req_platform == 'facebook':
            meta_data = {**meta_data, 'instagram_accounts': []}
        for fb in meta_data.get('facebook_pages', []):
            fb_item = {**fb, 'platform': 'facebook', 'account_tier': 'page', 'connection_source': 'meta_oauth'}
            acc = _upsert_social_account(org, fb_item, fallback_token=long_token, expires_in=expires_in)
            connected_objs.append(acc)
            fb_count += 1
        for ig in meta_data.get('instagram_accounts', []):
            ig_item = {**ig, 'platform': 'instagram', 'account_tier': ig.get('account_tier') or 'business'}
            acc = _upsert_social_account(org, ig_item, fallback_token=long_token, expires_in=expires_in)
            connected_objs.append(acc)
            ig_count += 1

        if not connected_objs:
            return Response({
                'success': False,
                'no_accounts_found': True,
                'session_id': session_key,
                'error': 'Meta authenticated your login, but found 0 Facebook Pages or linked Instagram Business accounts.',
                'help_text': 'Ensure your Facebook account administers a Facebook Page and/or linked Instagram Business profile.',
            }, status=status.HTTP_200_OK)

        accept_header = request.headers.get('Accept', '')
        if request.method == 'GET' and 'text/html' in accept_header and 'application/json' not in accept_header:
            from django.shortcuts import redirect
            frontend_url = getattr(settings, 'META_REDIRECT_URI', 'http://localhost:5173/social-accounts')
            return redirect(f"{frontend_url}?connected={len(connected_objs)}")

        all_accounts = _get_org_accounts_queryset(org)
        return Response({
            'success': True,
            'session_id': session_key,
            'connected_count': len(connected_objs),
            'facebook_pages_count': fb_count,
            'instagram_accounts_count': ig_count,
            'expires_in': expires_in,
            'connected_accounts': SocialAccountSerializer(connected_objs, many=True).data,
            'all_accounts': SocialAccountSerializer(all_accounts, many=True).data,
            'message': f"Connected {ig_count} Instagram and {fb_count} Facebook Page account(s).",
        }, status=status.HTTP_200_OK)


class ConnectStartView(views.APIView):
    """
    Step 1: Validates questionnaire answers and initializes connection flow.
    Returns the official Meta OAuth authorization URL scoped to user's organization.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def post(self, request):
        org = _get_request_org(request)
        platform = request.data.get('platform', 'instagram').lower()
        answers = request.data.get('answers', {})
        account_tier = (answers.get('account_tier') or answers.get('account_type') or '').lower()
        publishing_mode = (answers.get('publishing_mode') or '').lower()

        session_id = uuid.uuid4().hex

        if platform == 'instagram':
            if account_tier == 'personal' or publishing_mode == 'notification':
                MetaOAuthSession.objects.update_or_create(
                    session_id=session_id,
                    defaults={'organization': org, 'platform': platform, 'mode': 'notification', 'answers': answers, 'raw_meta_data': {}}
                )
                return Response({
                    'success': True,
                    'session_id': session_id,
                    'platform': 'instagram',
                    'account_tier': 'personal',
                    'publishing_mode': 'notification',
                    'mode': 'notification',
                    'auth_url': None,
                    'message': 'Instagram Personal profiles connect in Notification / Reminder Mode.',
                }, status=status.HTTP_200_OK)

            is_linked = answers.get('is_linked_to_page', True)
            connection_method = answers.get('connection_method', 'meta_oauth')
            if not is_linked and connection_method != 'instagram_login':
                return Response({
                    'error': 'Instagram Business/Creator Auto-Publishing via Meta requires linking to a Facebook Page.',
                    'help_text': 'Option 1: In Instagram App -> Edit Profile -> Public Business Information -> Page -> Connect Facebook Page. Option 2: Switch to Notification / Reminder Mode to plan and get reminded at queue times.',
                    'blocked': True,
                    'can_use_reminder': True,
                }, status=status.HTTP_400_BAD_REQUEST)

            if connection_method == 'instagram_login':
                ig_direct = get_instagram_login_oauth_url(custom_state=f"{session_id}:instagram:ig_direct")
                if ig_direct.get('is_configured'):
                    MetaOAuthSession.objects.update_or_create(
                        session_id=session_id,
                        defaults={'organization': org, 'platform': platform, 'mode': 'live', 'answers': answers, 'raw_meta_data': {}}
                    )
                    return Response({
                        'success': True,
                        'session_id': session_id,
                        'platform': 'instagram',
                        'account_tier': account_tier or 'creator',
                        'publishing_mode': 'automatic',
                        'mode': 'live',
                        'auth_url': ig_direct['oauth_url'],
                        'message': 'Direct Instagram Login authorization URL generated.',
                    }, status=status.HTTP_200_OK)

        elif platform == 'facebook':
            fb_type = answers.get('account_type', 'page')
            if fb_type == 'group' or publishing_mode == 'notification':
                MetaOAuthSession.objects.update_or_create(
                    session_id=session_id,
                    defaults={'organization': org, 'platform': platform, 'mode': 'notification', 'answers': answers, 'raw_meta_data': {}}
                )
                return Response({
                    'success': True,
                    'session_id': session_id,
                    'platform': 'facebook',
                    'account_tier': 'group',
                    'publishing_mode': 'notification',
                    'mode': 'notification',
                    'auth_url': None,
                    'message': 'Facebook Groups connect in Notification / Reminder Mode (Meta deprecated direct Group API posting).',
                }, status=status.HTTP_200_OK)
            if fb_type == 'profile':
                return Response({
                    'error': 'Personal Facebook Profiles are not supported.',
                    'help_text': 'Meta Graph API only supports Facebook Pages for automated publishing. Use a Facebook Page or connect a Group in Reminder Mode.',
                    'blocked': True,
                }, status=status.HTTP_400_BAD_REQUEST)

        elif platform in ('threads', 'linkedin', 'bluesky', 'substack', 'youtube', 'tiktok', 'mastodon'):
            MetaOAuthSession.objects.update_or_create(
                session_id=session_id,
                defaults={'organization': org, 'platform': platform, 'mode': 'notification', 'answers': answers, 'raw_meta_data': {}}
            )
            return Response({
                'success': True,
                'session_id': session_id,
                'platform': platform,
                'account_tier': account_tier or ('channel' if platform == 'youtube' else 'profile'),
                'publishing_mode': 'notification',
                'mode': 'notification',
                'oauth_configured': False,
                'auth_url': None,
                'message': f"{platform.title()} connects cleanly in Queue & Reminder Mode (no external {platform.title()} OAuth app configured in backend/.env).",
            }, status=status.HTTP_200_OK)

        oauth_info = get_meta_oauth_url(
            platform=platform,
            user_id=request.user.id,
            org_id=org.id,
            custom_state=f"{session_id}:{platform}",
        )
        is_live = oauth_info.get('is_configured', False)
        mode = 'live' if is_live else ('demo' if is_demo_mode() else 'unconfigured')

        MetaOAuthSession.objects.update_or_create(
            session_id=session_id,
            defaults={
                'organization': org,
                'platform': platform,
                'mode': mode,
                'answers': answers,
                'raw_meta_data': {},
            }
        )

        return Response({
            'success': True,
            'session_id': session_id,
            'platform': platform,
            'account_tier': account_tier or ('page' if platform == 'facebook' else 'business'),
            'publishing_mode': 'automatic',
            'mode': mode,
            'instagram_direct_configured': is_instagram_direct_configured(),
            'auth_url': oauth_info.get('oauth_url'),
            'message': 'Official Meta OAuth authorization URL generated.' if is_live else ('Demo Mode: choose sample accounts to try SocialSync.' if mode == 'demo' else 'Meta App credentials not set in backend/.env.'),
            'demo_mode': mode == 'demo',
        }, status=status.HTTP_200_OK)


class ConnectCallbackView(views.APIView):
    """
    Delegates cleanly to MetaCallbackView for compatibility with /api/social/connect/callback/.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        return MetaCallbackView()._handle(request)

    def post(self, request):
        return MetaCallbackView()._handle(request)


class ConnectAvailableView(views.APIView):
    """
    Step 3 & Multi-Account Discovery: Returns real Meta accounts discovered from live OAuth session
    scoped strictly to the authenticated user's organization.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def get(self, request):
        org = _get_request_org(request)
        session_id = request.query_params.get('session')
        platform = request.query_params.get('platform', 'instagram').lower()

        session_obj = None
        if session_id:
            session_obj = MetaOAuthSession.objects.filter(session_id=session_id, organization=org).first()
        if not session_obj:
            session_obj = MetaOAuthSession.objects.filter(organization=org, mode='live').order_by('-updated_at').first()

        active_qs = SocialAccount.objects.filter(organization=org, is_active=True).exclude(status='disconnected')
        active_ids = set(active_qs.values_list('account_id', flat=True))
        active_handles = {h.lower() for h in active_qs.values_list('username', flat=True)}

        raw_meta = {}
        target_platform = platform
        user_token = ''

        if session_obj:
            target_platform = platform or session_obj.platform
            if session_obj.user_access_token:
                user_token = decrypt_token(session_obj.user_access_token)
            if user_token:
                try:
                    live_meta = fetch_meta_user_accounts(user_token)
                    session_obj.raw_meta_data = _sanitize_meta_data_for_storage(live_meta)
                    session_obj.save(update_fields=['raw_meta_data', 'updated_at'])
                    raw_meta = live_meta
                except Exception:
                    raw_meta = session_obj.raw_meta_data or {}
            else:
                raw_meta = session_obj.raw_meta_data or {}

        live_accounts = _build_discovered_accounts(
            raw_meta,
            target_platform,
            active_ids=active_ids,
            active_handles=active_handles,
        )

        if is_demo_mode():
            demo_accounts = _build_discovered_accounts(
                demo_raw_meta(), target_platform,
                active_ids=active_ids, active_handles=active_handles,
            )
            for a in demo_accounts:
                a['connection_source'] = DEMO_SOURCE
            return Response({
                'success': True,
                'session_id': session_obj.session_id if session_obj else (session_id or ''),
                'platform': target_platform,
                'mode': 'demo',
                'demo_mode': True,
                'requires_oauth': False,
                'accounts': demo_accounts,
                'message': 'Demo Mode: sample accounts shown because Meta App keys are not set in backend/.env.',
            })

        if not session_obj or (not live_accounts and not user_token):
            return Response({
                'success': True,
                'session_id': session_id or '',
                'platform': target_platform,
                'mode': 'live' if is_meta_configured() else 'unconfigured',
                'requires_oauth': True,
                'accounts': [],
                'message': 'Please authenticate with Meta OAuth to discover your real accounts.',
            })

        return Response({
            'success': True,
            'session_id': session_obj.session_id if session_obj else (session_id or ''),
            'platform': target_platform,
            'mode': 'live',
            'requires_oauth': False,
            'accounts': live_accounts,
        })


class LookupInstagramView(views.APIView):
    """
    Live Instagram Business/Creator profile lookup via Meta Graph API business_discovery.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def get(self, request):
        username = (request.query_params.get('username') or '').strip()
        return self._lookup(request, [username] if username else [])

    def post(self, request):
        raw = request.data.get('usernames') or request.data.get('username') or ''
        if isinstance(raw, str):
            handles = [h.strip() for h in raw.replace(',', ' ').split() if h.strip()]
        else:
            handles = [str(h).strip() for h in raw if str(h).strip()]
        return self._lookup(request, handles)

    def _lookup(self, request, handles):
        if not handles:
            return Response({'error': 'Please provide one or more Instagram usernames.'}, status=status.HTTP_400_BAD_REQUEST)

        org = _get_request_org(request)
        ig_biz_id, access_token = get_live_meta_context(org=org)
        if not ig_biz_id or not access_token:
            return Response({
                'error': 'Please authenticate with Meta OAuth first to fetch real Instagram accounts.',
                'requires_oauth': True,
            }, status=status.HTTP_400_BAD_REQUEST)

        active_qs = SocialAccount.objects.filter(organization=org, is_active=True).exclude(status='disconnected')
        active_ids = set(active_qs.values_list('account_id', flat=True))
        active_handles = {h.lower() for h in active_qs.values_list('username', flat=True)}

        profiles = []
        errors = []
        for h in handles:
            try:
                p = lookup_instagram_profile_live(h, ig_business_id=ig_biz_id, access_token=access_token)
                clean_u = p['username']
                profiles.append({
                    'id': p['id'],
                    'account_id': p['id'],
                    'username': clean_u,
                    'name': p['name'],
                    'display_name': p['name'],
                    'biography': p['biography'],
                    'followers_count': p['followers_count'],
                    'follows_count': p['follows_count'],
                    'media_count': p['media_count'],
                    'posts_count': p['media_count'],
                    'profile_picture_url': p['profile_picture_url'],
                    'avatar': p['profile_picture_url'],
                    'platform': 'instagram',
                    'type': 'Instagram Business' if p['connection_source'] == 'meta_oauth' else 'Instagram Business / Creator',
                    'connection_source': p['connection_source'],
                    'already_connected': p['id'] in active_ids or clean_u.lower() in active_handles,
                })
            except Exception as exc:
                errors.append(scrub_secrets(exc))

        return Response({
            'success': len(profiles) > 0,
            'accounts': profiles,
            'errors': errors,
        }, status=status.HTTP_200_OK if profiles else status.HTTP_400_BAD_REQUEST)


class ConnectConfirmView(views.APIView):
    """
    Step 4: Connects selected real accounts with Fernet-encrypted tokens scoped to the org.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def post(self, request, selected_accounts=None, server_tokens=None):
        # ``selected_accounts`` / ``server_tokens`` are only passed by trusted server code
        # (ConnectBulkView). Tokens sent by the client are never accepted.
        if selected_accounts is None:
            selected_accounts = request.data.get('selected_accounts') or request.data.get('accounts') or []
        server_tokens = server_tokens or {}
        session_id = request.data.get('session_id') or ''

        if not selected_accounts:
            return Response({'error': 'Please select at least one account to connect.'}, status=status.HTTP_400_BAD_REQUEST)

        org = _get_request_org(request)

        fallback_token = ''
        token_by_account_id = {}
        session_obj = MetaOAuthSession.objects.filter(session_id=session_id, organization=org).first() if session_id else None
        if not session_obj:
            session_obj = MetaOAuthSession.objects.filter(organization=org, mode='live').order_by('-updated_at').first()

        if session_obj and session_obj.user_access_token:
            fallback_token = decrypt_token(session_obj.user_access_token)
            try:
                live_meta = fetch_meta_user_accounts(fallback_token)
                for ig in live_meta.get('instagram_accounts', []):
                    if ig.get('id') and ig.get('access_token'):
                        token_by_account_id[str(ig['id'])] = ig['access_token']
                for fb in live_meta.get('facebook_pages', []):
                    if fb.get('id') and fb.get('access_token'):
                        token_by_account_id[str(fb['id'])] = fb['access_token']
            except Exception:
                pass

        if not fallback_token:
            _, live_tok = get_live_meta_context(org=org)
            fallback_token = live_tok or ''

        connected = []
        for item in selected_accounts:
            if not isinstance(item, dict):
                continue
            item = {k: v for k, v in item.items() if k != 'access_token'}
            acc_id = str(item.get('id') or item.get('account_id') or '')
            tok = server_tokens.get(acc_id) or token_by_account_id.get(acc_id) or fallback_token
            if is_demo_mode() and acc_id.startswith('demo_'):
                item = dict(item, connection_source=DEMO_SOURCE)
                tok = DEMO_TOKEN
            acc = _upsert_social_account(org, item, fallback_token=tok)
            if tok == DEMO_TOKEN:
                try:
                    from .demo_service import seed_demo_history
                    seed_demo_history(acc, user=request.user)
                except Exception as exc:  # demo data is best-effort
                    print(f"[demo] seeding failed for {acc.username}: {exc}")
            connected.append(acc)

        all_accounts = _get_org_accounts_queryset(org)
        return Response({
            'success': True,
            'message': (f"Connected {len(connected)} demo account(s)." if is_demo_mode() else f"Successfully connected {len(connected)} real account(s) via Meta Graph API."),
            'connected_accounts': SocialAccountSerializer(connected, many=True).data,
            'all_accounts': SocialAccountSerializer(all_accounts, many=True).data,
        }, status=status.HTTP_201_CREATED)

class PublishPostView(views.APIView):
    """
    Publishing API: Publishes or schedules content to selected Instagram/Facebook accounts
    using the unified create_post_and_dispatch pipeline.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from apps.scheduling.services import create_post_and_dispatch

        org = _get_request_org(request)
        data = dict(request.data)
        if not data.get('mode') and not data.get('dispatch_type'):
            data['mode'] = 'schedule' if (data.get('schedule_time') or data.get('scheduled_time')) else 'now'
        if data.get('schedule_time') and not data.get('scheduled_time'):
            data['scheduled_time'] = data['schedule_time']

        payload, code = create_post_and_dispatch(org, request.user, data)
        if code >= 400:
            return Response(payload, status=code)

        results = payload.get('results') or []
        auto_count = sum(1 for r in results if r.get('success') and not r.get('reminder'))
        reminder_count = sum(1 for r in results if r.get('reminder'))
        msg_parts = []
        if auto_count:
            msg_parts.append(f"Published automatically to {auto_count} channel(s) via Meta Graph API")
        if reminder_count:
            msg_parts.append(f"Dispatched {reminder_count} publishing reminder(s)")

        if payload.get('confirmation') and not results:
            payload['scheduled'] = True
            payload['message'] = payload['confirmation'].get('confirmation_message', 'Post scheduled successfully.')
        elif msg_parts:
            payload['message'] = ' & '.join(msg_parts) + '.'

        return Response(payload, status=status.HTTP_200_OK if payload.get('mode') == 'now' else code)

class DisconnectAccountView(views.APIView):
    """
    Disconnects a specific SocialAccount scoped to user's organization,
    marking status='disconnected' & clearing credentials while keeping analytics history.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def delete(self, request, pk):
        return self._disconnect(request, pk)

    def post(self, request, pk):
        return self._disconnect(request, pk)

    def _disconnect(self, request, pk):
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'error': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        username = acc.username
        acc.status = 'disconnected'
        acc.is_active = False
        acc.access_token = ''
        acc.token_expires_at = None
        acc.save(update_fields=['status', 'is_active', 'access_token', 'token_expires_at'])
        OAuthCredential.objects.filter(social_account=acc).delete()
        return Response({
            'success': True,
            'account_id': acc.id,
            'detail': f"Account {username} disconnected successfully.",
        }, status=status.HTTP_200_OK)


class DisconnectAllAccountsView(views.APIView):
    """
    Disconnects all connected social accounts for the authenticated user's organization.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def delete(self, request):
        return self._disconnect_all(request)

    def post(self, request):
        return self._disconnect_all(request)

    def _disconnect_all(self, request):
        org = _get_request_org(request)
        qs = SocialAccount.objects.filter(organization=org).exclude(status='disconnected')
        count = qs.count()
        qs.update(status='disconnected', is_active=False, access_token='', token_expires_at=None)
        OAuthCredential.objects.filter(organization=org).delete()
        MetaOAuthSession.objects.filter(organization=org).delete()
        return Response({
            'success': True,
            'message': f'All {count} social account(s) disconnected successfully.',
            'all_accounts': [],
        }, status=status.HTTP_200_OK)


class ReconnectAccountView(views.APIView):
    """
    POST /api/accounts/<pk>/reconnect/ -> attempts real Meta token refresh;
    marks expired + returns OAuth re-authorization URL on failure.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def post(self, request, pk):
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'error': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)

        if acc.publishing_mode == 'notification' or acc.platform not in ('instagram', 'facebook'):
            acc.status = 'reminder'
            acc.is_active = True
            acc.last_synced_at = timezone.now()
            acc.save(update_fields=['status', 'is_active', 'last_synced_at'])
            return Response({
                'success': True,
                'detail': f'Reminder channel {acc.username} verified active.',
                'account': SocialAccountSerializer(acc).data,
            }, status=status.HTTP_200_OK)

        ok, msg = attempt_account_token_refresh(acc)
        acc.refresh_from_db()
        if ok:
            return Response({
                'success': True,
                'refreshed': True,
                'detail': f'OAuth token for {acc.username} refreshed cleanly via Meta Graph API.',
                'account': SocialAccountSerializer(acc).data,
            }, status=status.HTTP_200_OK)

        oauth_info = get_meta_oauth_url(
            platform=acc.platform,
            user_id=request.user.id,
            org_id=org.id,
        )
        return Response({
            'success': False,
            'requires_reauth': True,
            'error': msg,
            'oauth_url': oauth_info.get('oauth_url'),
            'account': SocialAccountSerializer(acc).data,
        }, status=status.HTTP_400_BAD_REQUEST)


class RefreshTokenView(ReconnectAccountView):
    """Compatibility alias for /api/social-accounts/<pk>/refresh/."""
    pass


class SyncAccountView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = _get_request_org(request)
        try:
            acc = sync_connected_account(pk, org=org)
            try:
                from .meta_service import reconcile_deleted_posts
                removed = reconcile_deleted_posts(acc)
            except Exception:  # noqa: BLE001 - never fail the sync because of this check
                removed = 0
            return Response({
                'success': True,
                'removed_posts': removed,
                'detail': f'Account {acc.username} synchronized with Meta Graph API.'
                          + (f' {removed} post(s) you deleted on {acc.platform.title()} were removed from Sent.' if removed else ''),
                'account': SocialAccountSerializer(acc).data,
            }, status=status.HTTP_200_OK)
        except SocialAccount.DoesNotExist:
            return Response({'error': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        except Exception as exc:
            acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
            return Response({
                'success': False,
                'error': scrub_secrets(exc),
                'account': SocialAccountSerializer(acc).data if acc else None,
            }, status=status.HTTP_400_BAD_REQUEST)

# Compatibility & Live Verification endpoints
class OAuthUrlView(views.APIView):
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def get(self, request):
        org = _get_request_org(request)
        platform = request.query_params.get('platform', 'instagram').lower()
        method = request.query_params.get('method', '').lower()
        redirect_uri = request.query_params.get('redirect_uri')

        if platform == 'instagram' and method != 'meta_oauth' and is_instagram_direct_configured():
            ig_info = get_instagram_login_oauth_url(redirect_uri=redirect_uri)
            return Response({
                **ig_info,
                'auth_provider': 'instagram_direct',
                'instagram_direct_configured': True,
            }, status=status.HTTP_200_OK)

        info = get_meta_oauth_url(
            platform=platform,
            redirect_uri=redirect_uri,
            user_id=request.user.id,
            org_id=org.id,
        )
        info['auth_provider'] = 'meta_oauth'
        info['instagram_direct_configured'] = is_instagram_direct_configured()
        return Response(info, status=status.HTTP_200_OK)

class OAuthCallbackView(views.APIView):
    permission_classes = [permissions.AllowAny]
    def post(self, request):
        return MetaCallbackView()._handle(request)

class ConnectAccountView(views.APIView):
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]
    def post(self, request):
        platform = request.data.get('platform', 'instagram').lower()
        name = (request.data.get('name') or '').strip()
        if not name:
            return Response({'error': 'Account name/username is required.'}, status=status.HTTP_400_BAD_REQUEST)
        account_item = {
            'platform': platform,
            'name': name,
            'username': name,
            'account_id': request.data.get('account_id'),
            'avatar': request.data.get('profile_image_url') or request.data.get('avatar') or '',
            'followers_count': int(request.data.get('followers_count') or 0),
        }
        return ConnectConfirmView().post(request, selected_accounts=[account_item])

class VerifyAndConnectInstagramView(views.APIView):
    """
    Verifies and connects an authentic Instagram Business/Creator account live via Meta Graph API.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]
    def post(self, request):
        org = _get_request_org(request)
        username = (request.data.get('username') or '').strip()
        if not username:
            return Response({'error': 'Please provide a valid Instagram username.'}, status=status.HTTP_400_BAD_REQUEST)

        is_business = request.data.get('is_business_or_creator', True)
        if isinstance(is_business, str):
            is_business = is_business.lower() not in ['false', '0', 'no']
        is_linked = request.data.get('is_linked_to_page', True)
        if isinstance(is_linked, str):
            is_linked = is_linked.lower() not in ['false', '0', 'no']

        clean_handle = f"@{username.lstrip('@')}"
        if not is_business:
            return Response({
                'error': f"'{clean_handle}' is currently a Personal Instagram account.",
                'resolution': "Meta Graph API strictly requires an Instagram Business or Creator account.",
            }, status=status.HTTP_400_BAD_REQUEST)

        if not is_linked:
            return Response({
                'error': f"'{clean_handle}' is not linked to a Facebook Page.",
                'resolution': "Meta OAuth requires that your Instagram account be linked to a Facebook Page.",
            }, status=status.HTTP_400_BAD_REQUEST)

        ig_biz_id, access_token = get_live_meta_context(org=org)
        try:
            live_profile = lookup_instagram_profile_live(username, ig_business_id=ig_biz_id, access_token=access_token)
        except Exception as exc:
            return Response({
                'error': scrub_secrets(exc),
                'requires_oauth': not bool(ig_biz_id),
            }, status=status.HTTP_400_BAD_REQUEST)

        acc = _upsert_social_account(org, {
            **live_profile,
            'platform': 'instagram',
        })
        all_accounts = _get_org_accounts_queryset(org)
        return Response({
            'success': True,
            'message': f"Real account {acc.username} verified and connected via Meta Graph API!",
            'account': SocialAccountSerializer(acc).data,
            'all_accounts': SocialAccountSerializer(all_accounts, many=True).data,
        }, status=status.HTTP_201_CREATED)

class DetectedAccountsView(views.APIView):
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]
    def get(self, request):
        return ConnectAvailableView().get(request)

class ConnectBulkView(views.APIView):
    """
    Connects multiple authentic Meta accounts at once scoped to user's organization.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def post(self, request):
        org = _get_request_org(request)
        raw_accounts = request.data.get('accounts') or request.data.get('selected_accounts') or []
        raw_handles = request.data.get('handles') or []

        if isinstance(raw_handles, str):
            raw_handles = [h.strip() for h in raw_handles.replace(',', ' ').split() if h.strip()]

        accounts_to_connect = [
            {k: v for k, v in a.items() if k != 'access_token'}
            for a in raw_accounts if isinstance(a, dict)
        ]
        server_tokens = {}
        existing_usernames = {
            (a.get('username') or a.get('name') or '').lower().lstrip('@')
            for a in accounts_to_connect
        }

        ig_biz_id, access_token = get_live_meta_context(org=org)
        errors = []
        for h in raw_handles:
            clean = h.strip().lstrip('@').lower()
            if not clean or clean in existing_usernames:
                continue
            try:
                live_profile = lookup_instagram_profile_live(clean, ig_business_id=ig_biz_id, access_token=access_token)
                existing_usernames.add(clean)
                tok = live_profile.pop('access_token', '')
                if tok:
                    server_tokens[str(live_profile['id'])] = tok
                accounts_to_connect.append({
                    **live_profile,
                    'platform': 'instagram',
                })
            except Exception as exc:
                errors.append(scrub_secrets(exc))

        if not accounts_to_connect:
            return Response({
                'error': errors[0] if errors else 'No valid Meta accounts provided or discovered.',
                'errors': errors,
                'requires_oauth': not bool(ig_biz_id),
            }, status=status.HTTP_400_BAD_REQUEST)

        return ConnectConfirmView().post(
            request, selected_accounts=accounts_to_connect, server_tokens=server_tokens,
        )


class ConnectReminderChannelView(views.APIView):
    """
    Buffer-style Notification / Reminder channel onboarding scoped by Organization.
    """
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def post(self, request):
        platform = (request.data.get('platform') or '').lower().strip()
        raw_handle = (request.data.get('username') or request.data.get('handle') or '').strip()
        display_name = (request.data.get('display_name') or '').strip()
        account_tier = (request.data.get('account_tier') or 'profile').lower().strip()
        profile_picture_url = (request.data.get('profile_picture_url') or '').strip()
        account_tz = (request.data.get('timezone') or 'UTC').strip() or 'UTC'

        valid_platforms = {choice[0] for choice in SocialAccount.PLATFORM_CHOICES}
        if platform not in valid_platforms:
            return Response({'error': f"Unsupported channel platform '{platform}'."}, status=status.HTTP_400_BAD_REQUEST)
        if not raw_handle:
            return Response({'error': 'Please enter your real channel handle or page name.'}, status=status.HTTP_400_BAD_REQUEST)

        avatar_file = request.FILES.get('avatar_file') if hasattr(request, 'FILES') else None
        if avatar_file:
            if avatar_file.size > 2 * 1024 * 1024:
                return Response({'error': 'Avatar image must be less than 2 MB.'}, status=status.HTTP_400_BAD_REQUEST)
            ext = os.path.splitext(avatar_file.name or '')[1].lower()
            if ext not in ('.png', '.jpg', '.jpeg', '.webp'):
                return Response({'error': 'Unsupported avatar image format. Use PNG, JPG, or WEBP.'}, status=status.HTTP_400_BAD_REQUEST)
            avatars_dir = os.path.join(settings.MEDIA_ROOT, 'channel_avatars')
            os.makedirs(avatars_dir, exist_ok=True)
            filename = f"{uuid.uuid4().hex}{ext}"
            file_path = os.path.join(avatars_dir, filename)
            with open(file_path, 'wb+') as dest:
                for chunk in avatar_file.chunks():
                    dest.write(chunk)
            media_prefix = getattr(settings, 'MEDIA_URL', '/media/').rstrip('/')
            profile_picture_url = f"{media_prefix}/channel_avatars/{filename}"

        org = _get_request_org(request)
        clean_handle = raw_handle.lstrip('@')
        acc_id = f"rem_{platform}_{clean_handle.lower().replace(' ', '_')}"

        acc = _upsert_social_account(org, {
            'id': acc_id,
            'account_id': acc_id,
            'platform': platform,
            'username': raw_handle,
            'display_name': display_name or clean_handle,
            'profile_picture_url': profile_picture_url,
            'account_tier': account_tier,
            'publishing_mode': 'notification',
            'connection_source': 'reminder_mode',
            'timezone': account_tz,
            'followers_count': 0,
            'media_count': 0,
        })

        all_accounts = _get_org_accounts_queryset(org)
        return Response({
            'success': True,
            'message': f"{acc.username} connected on {platform.title()} in Notification / Reminder Mode.",
            'account': SocialAccountSerializer(acc).data,
            'all_accounts': SocialAccountSerializer(all_accounts, many=True).data,
        }, status=status.HTTP_201_CREATED)


class HomeSummaryView(views.APIView):
    """
    Workspace Summary computed strictly from live PostgreSQL state scoped to user's organization.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = _get_request_org(request)
        goal_target = max(1, int(getattr(org, 'weekly_posting_goal', 3) or 3))

        channels = _get_org_accounts_queryset(org)
        queued_qs = ScheduledPost.objects.filter(organization=org, status='queued').order_by('scheduled_time')
        today = timezone.now().date()
        week_start = today - timedelta(days=today.weekday())
        thirty_days_ago = timezone.now() - timedelta(days=30)

        recent_history = PublishingHistory.objects.filter(organization=org, published_at__gte=thirty_days_ago, status='success')
        published_days = sorted({h.published_at.date() for h in recent_history}, reverse=True)
        active_days_30 = len(published_days)
        consistency_score = min(100, round((active_days_30 / 12) * 100)) if active_days_30 > 0 else 0

        streak_days = 0
        if published_days:
            cursor = today if published_days[0] == today else (today - timedelta(days=1))
            day_set = set(published_days)
            while cursor in day_set:
                streak_days += 1
                cursor -= timedelta(days=1)

        all_success_history = PublishingHistory.objects.filter(organization=org, status='success').values_list('published_at', flat=True)
        posts_by_week = {}
        week_mondays_set = set()
        for dt in all_success_history:
            d = dt.date()
            iso = d.isocalendar()
            wk_key = (iso.year, iso.week)
            posts_by_week[wk_key] = posts_by_week.get(wk_key, 0) + 1
            week_mondays_set.add(d - timedelta(days=d.weekday()))

        week_mondays = sorted(week_mondays_set)
        streak_runs = []
        for wk in week_mondays:
            if streak_runs and wk - streak_runs[-1][1] == timedelta(days=7):
                start_wk, _, length = streak_runs[-1]
                streak_runs[-1] = (start_wk, wk, length + 1)
            else:
                streak_runs.append((wk, wk, 1))

        last_monday = week_start - timedelta(days=7)
        posted_this_week = bool(streak_runs and streak_runs[-1][1] == week_start)
        if streak_runs and streak_runs[-1][1] in (week_start, last_monday):
            week_streak = streak_runs[-1][2]
            last_streak = streak_runs[-2][2] if len(streak_runs) > 1 else 0
        else:
            week_streak = 0
            last_streak = streak_runs[-1][2] if streak_runs else 0

        longest_streak = max((r[2] for r in streak_runs), default=0)
        scheduled_this_week = queued_qs.filter(
            scheduled_time__date__gte=week_start,
            scheduled_time__date__lte=week_start + timedelta(days=6),
        ).count()

        posts_this_week = PublishingHistory.objects.filter(
            organization=org,
            status='success',
            published_at__date__gte=week_start,
        ).count()
        posting_goals_count = sum(1 for count in posts_by_week.values() if count >= goal_target)
        posting_goal_progress = min(100, round((posts_this_week / goal_target) * 100)) if goal_target > 0 else 0

        visible_comments = (Comment.objects.filter(organization=org, is_hidden=False, social_account__is_active=True)
                            .exclude(social_account__status='disconnected')
                            .select_related('social_account').order_by('-created_at'))
        total_comments = visible_comments.count()
        replied_comments = visible_comments.filter(replies__isnull=False).distinct().count()
        comment_score = round((replied_comments / total_comments) * 100) if total_comments > 0 else 0
        recent_comments = []
        for c in visible_comments[:4]:
            recent_comments.append({
                'id': c.id,
                'author_name': c.author_name,
                'author_avatar': c.author_avatar or '',
                'content': c.content[:140],
                'sentiment': c.sentiment,
                'is_read': c.is_read,
                'reply_count': c.replies.count(),
                'platform': c.social_account.platform if c.social_account else 'instagram',
                'account_username': c.social_account.username if c.social_account else '',
                'post_id': str(c.post_id or ''),
                'created_at': c.created_at.isoformat(),
            })

        def _post_thumb(post):
            """First photo/video thumbnail of a post, and how many media items it has."""
            if not post:
                return '', 0, ''
            items = list(post.media_items.select_related('media_file').order_by('order')[:10])
            if not items:
                return '', 0, ''
            mf = items[0].media_file
            url = (mf.thumbnail.url if mf.thumbnail else '') or (mf.file.url if mf.file and mf.file_type == 'image' else '') or mf.external_url or ''
            return url, len(items), mf.file_type

        next_queued = queued_qs.first()
        recent_queued = []
        for s in queued_qs[:5]:
            first_acc = s.social_accounts.first()
            thumb, media_count, media_kind = _post_thumb(s.post)
            recent_queued.append({
                'thumbnail': thumb,
                'media_count': media_count,
                'media_type': media_kind,
                'post_type': s.post.post_type if s.post else 'feed',
                'id': s.id,
                'title': s.post.title if s.post else 'Untitled Post',
                'caption': (s.post.caption_text or '')[:120] if s.post else '',
                'scheduled_time': s.scheduled_time.isoformat(),
                'dispatch_type': s.dispatch_type,
                'publishing_mode': s.publishing_mode,
                'status': s.status,
                'channel_username': first_acc.username if first_acc else '',
                'channel_platform': first_acc.platform if first_acc else '',
            })

        return Response({
            'connected_channels_count': channels.count(),
            'auto_publish_channels_count': channels.filter(publishing_mode='automatic').count(),
            'reminder_channels_count': channels.filter(publishing_mode='notification').count(),
            'queued_posts_count': queued_qs.count(),
            'scheduled_today_count': queued_qs.filter(scheduled_time__date=today).count(),
            'published_posts_count': Post.objects.filter(organization=org, status='published').count(),
            'draft_posts_count': Post.objects.filter(organization=org, status='draft').count(),
            'pending_approvals_count': Post.objects.filter(organization=org, status='pending_approval').count(),
            'publishing_paused': bool(getattr(org, 'publishing_paused', False)),
            'require_post_approval': bool(getattr(org, 'require_post_approval', False)),
            'reminders_sent_count': ScheduledPost.objects.filter(organization=org, status='reminder_sent').count(),
            'weekly_slots_count': ChannelScheduleSlot.objects.filter(organization=org, social_account__is_active=True, is_active=True).count(),
            'consistency_score': consistency_score,
            'active_days_30': active_days_30,
            'publishing_streak_days': streak_days,
            'week_streak': week_streak,
            'last_streak': last_streak,
            'longest_streak': longest_streak,
            'posted_this_week': posted_this_week,
            'scheduled_this_week': scheduled_this_week,
            'posting_goal_target': goal_target,
            'posts_this_week': posts_this_week,
            'posting_goals_count': posting_goals_count,
            'posting_goal_progress': posting_goal_progress,
            'comment_score': comment_score,
            'total_comments': total_comments,
            'replied_comments': replied_comments,
            'recent_comments': recent_comments,
            'automation_rules_count': AutomationRule.objects.filter(
                organization=org,
                is_active=True,
                action_type='dm_flow',
            ).count(),
            'unread_notifications_count': Notification.objects.filter(organization=org, is_read=False).count(),
            'expiring_accounts_count': SocialAccountSerializer(channels, many=True).data and sum(1 for item in SocialAccountSerializer(channels, many=True).data if item.get('is_token_expired') or item.get('is_token_expiring_soon')),
            'next_queue_post': {
                'id': next_queued.id,
                'title': next_queued.post.title,
                'scheduled_time': next_queued.scheduled_time.isoformat(),
            } if next_queued else None,
            'recent_queued': recent_queued,
            'channels': SocialAccountSerializer(channels, many=True).data,
        })

    def patch(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': IsWorkspaceAdmin.message}, status=status.HTTP_403_FORBIDDEN)
        org = _get_request_org(request)
        goal = request.data.get('weekly_posting_goal')
        if goal is not None:
            try:
                parsed = max(1, min(50, int(goal)))
            except (TypeError, ValueError):
                return Response({'error': 'Invalid weekly_posting_goal value.'}, status=status.HTTP_400_BAD_REQUEST)
            org.weekly_posting_goal = parsed
            org.save(update_fields=['weekly_posting_goal', 'updated_at'])
        return self.get(request)


class AccountOverviewView(views.APIView):
    """Everything about ONE connected account, strictly isolated to that account."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        from django.db.models import Sum, Count, Max
        from django.utils import timezone as dj_tz
        from apps.content.models import PostTarget
        from apps.comments.models import Comment
        from apps.analytics.models import PostAnalytics, AccountAnalytics

        org = _get_request_org(request)
        try:
            acc = SocialAccount.objects.get(pk=pk, organization=org)
        except SocialAccount.DoesNotExist:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)

        def media_of(post):
            item = post.media_items.select_related('media_file').order_by('order').first()
            if not item:
                return None, None
            mf = item.media_file
            url = mf.external_url or (request.build_absolute_uri(mf.file.url) if mf.file else '')
            return url, mf.file_type

        def target_row(t):
            url, kind = media_of(t.post)
            stats = PostAnalytics.objects.filter(account=acc, post=t.post).aggregate(
                likes=Max('likes'), comments=Max('comments'), reach=Max('reach'),
                shares=Max('shares'), saves=Max('saves'))
            sched = t.post.schedules.order_by('-id').first() if t.post_id else None
            return {
                'target_id': t.id,
                'post_id': t.post_id,
                'schedule_id': sched.id if sched else None,
                'caption': (t.custom_caption or t.post.caption_text or '')[:400],
                'post_type': t.post.post_type,
                'status': t.status,
                'scheduled_at': t.scheduled_at or t.post.scheduled_at,
                'published_at': t.published_at,
                'permalink': t.permalink,
                'error': t.error_message,
                'media_url': url,
                'media_type': kind,
                'stats': {k: (v or 0) for k, v in stats.items()},
            }

        targets = PostTarget.objects.filter(account=acc).select_related('post')
        upcoming_q = targets.filter(status__in=['queued', 'publishing', 'reminder_sent']).order_by('scheduled_at')
        sent_q = targets.filter(status='published').order_by('-published_at', '-updated_at')
        failed_q = targets.filter(status='failed').order_by('-updated_at')
        drafts_q = targets.filter(status='draft').order_by('-updated_at')

        totals = PostAnalytics.objects.filter(account=acc).aggregate(
            likes=Sum('likes'), comments=Sum('comments'), reach=Sum('reach'),
            impressions=Sum('impressions'), shares=Sum('shares'), saves=Sum('saves'))
        totals = {k: (v or 0) for k, v in totals.items()}
        snaps = list(AccountAnalytics.objects.filter(social_account=acc).order_by('snapshot_at')
                     .values('snapshot_at', 'followers_count', 'engagement_rate', 'reach_30d'))[-30:]
        latest = snaps[-1] if snaps else {}
        growth = (snaps[-1]['followers_count'] - snaps[0]['followers_count']) if len(snaps) > 1 else 0

        comments = Comment.objects.filter(social_account=acc).exclude(status='deleted')
        comment_counts = dict(comments.values_list('status').annotate(n=Count('id')))
        sentiment = dict(comments.values_list('sentiment').annotate(n=Count('id')))
        recent_comments = [{
            'id': c.id, 'author': c.author_username or c.author_name, 'avatar': c.author_avatar,
            'text': c.content[:300], 'sentiment': c.sentiment, 'status': c.status,
            'post_title': c.post_title, 'created_at': c.external_created_at or c.created_at,
        } for c in comments.order_by('-created_at')[:15]]

        slots = [{'day': s.day_of_week, 'time': s.time_slot.strftime('%H:%M')}
                 for s in acc.schedule_slots.filter(is_active=True).order_by('day_of_week', 'time_slot')]

        return Response({
            'account': SocialAccountSerializer(acc).data,
            'counts': {
                'upcoming': upcoming_q.count(), 'sent': sent_q.count(),
                'failed': failed_q.count(), 'drafts': drafts_q.count(),
                'comments_total': comments.count(), 'comments_unread': comment_counts.get('unread', 0),
            },
            'upcoming': [target_row(t) for t in upcoming_q[:20]],
            'sent': [target_row(t) for t in sent_q[:20]],
            'failed': [target_row(t) for t in failed_q[:10]],
            'drafts': [target_row(t) for t in drafts_q[:10]],
            'analytics': {
                'totals': totals,
                'followers': acc.followers_count,
                'follower_growth_30d': growth,
                'engagement_rate': latest.get('engagement_rate', 0),
                'reach_30d': latest.get('reach_30d', 0),
                'history': snaps,
            },
            'comments': {'recent': recent_comments, 'by_status': comment_counts, 'by_sentiment': sentiment},
            'schedule_slots': slots,
            'generated_at': dj_tz.now(),
        })


class AccountMediaView(views.APIView):
    """All posts on an Instagram account / Facebook Page (members only see assigned accounts)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        from .media_service import MediaError, list_account_media
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            order = 'oldest' if request.query_params.get('order') == 'oldest' else 'newest'
            data = list_account_media(acc, after=request.query_params.get('after') or None, order=order)
        except MediaError as exc:
            return Response({'detail': exc.message}, status=exc.status)
        data['media_count'] = acc.media_count
        data['can_delete'] = is_workspace_admin(request.user)
        return Response(data)


class AccountMediaDeleteView(views.APIView):
    """Delete or change a post on Instagram/Facebook (workspace admins only)."""
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def delete(self, request, pk, media_id):
        from .media_service import MediaError, delete_account_media
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        try:
            result = delete_account_media(acc, media_id) or {}
        except MediaError as exc:
            return Response({'detail': exc.message}, status=exc.status)
        if acc.media_count:
            acc.media_count = max(0, acc.media_count - 1)
            acc.save(update_fields=['media_count'])
        return Response({'deleted': True, 'id': media_id, 'flows': result.get('flows') or {'deleted': 0, 'updated': 0}})

    def patch(self, request, pk, media_id):
        """{comments_enabled: bool} for Instagram, {caption: str} for Facebook posts."""
        from .media_service import MediaError, update_account_media
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        data = request.data
        enabled = data.get('comments_enabled') if 'comments_enabled' in data else None
        if enabled is not None and not isinstance(enabled, bool):
            enabled = str(enabled).lower() in ('1', 'true', 'yes', 'on')
        try:
            update_account_media(acc, media_id, comments_enabled=enabled,
                                 caption=data.get('caption') if 'caption' in data else None)
        except MediaError as exc:
            return Response({'detail': exc.message}, status=exc.status)
        return Response({'updated': True, 'id': media_id})


class AccountMediaInsightsView(views.APIView):
    """Views / reach / saves / shares for a page of posts (loaded after the posts themselves)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        from .media_service import get_media_insights
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        ids = [i for i in (request.query_params.get('ids') or '').split(',') if i.strip()]
        return Response(get_media_insights(acc, ids))


class AccountAudioSearchView(views.APIView):
    """GET /api/accounts/<pk>/audio/?q=...  songs Instagram allows on Reels (empty q = trending)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        from .media_service import MediaError, browse_instagram_audio, cached_audio_search, smart_audio_search
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        q = request.query_params.get('q', '').strip()
        audio_type = request.query_params.get('type', 'music')
        try:
            from .publish_service import last_song_result
            song_status = last_song_result(acc)   # MUSIC / ORIGINAL_SOUND / '' - did Instagram add our last song?
            if request.query_params.get('browse') and not q and audio_type == 'music':
                return Response({'songs': browse_instagram_audio(acc), 'last_song_result': song_status})
            if q:
                return Response({**smart_audio_search(acc, q, audio_type), 'last_song_result': song_status})
            songs = cached_audio_search(acc, q, audio_type)
        except MediaError as exc:
            return Response({'detail': exc.message}, status=exc.status)
        return Response({'songs': songs, 'last_song_result': song_status})


class AccountUserLookupView(views.APIView):
    """GET /api/accounts/<pk>/users/lookup/?username=...  Preview an Instagram account for collaborators."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        from .media_service import lookup_instagram_user
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        result = lookup_instagram_user(acc, request.query_params.get('username', ''))
        if result is None:
            return Response({'detail': 'Enter a valid Instagram username.'}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result)


class AccountLocationSearchView(views.APIView):
    """GET /api/accounts/<pk>/locations/?q=...  Instagram places for a real location tag."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        from .media_service import search_instagram_locations
        org = _get_request_org(request)
        acc = SocialAccount.objects.filter(pk=pk, organization=org).first()
        if not acc:
            return Response({'detail': 'Account not found.'}, status=status.HTTP_404_NOT_FOUND)
        places, note = search_instagram_locations(acc, request.query_params.get('q', ''))
        return Response({'places': places, 'note': note})
