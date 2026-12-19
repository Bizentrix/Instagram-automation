import re
from apps.accounts.scoping import current_scope
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import resolve_user_organization
from apps.accounts.security_utils import parse_bool, validate_public_http_url
from apps.social_accounts.models import SocialAccount
from .models import AutomationLog, AutomationRule
from .serializers import AutomationLogSerializer, AutomationRuleSerializer


def _validate_org_account(org, raw_account_id):
    if raw_account_id in (None, '', 'all', 'ALL'):
        if current_scope() is not None:
            # Members can't create "all accounts" rules: that would reach
            # accounts they were never given.
            raise ValueError('Choose one of your accounts for this rule.')
        return None
    try:
        acc_id = int(raw_account_id)
    except (TypeError, ValueError):
        raise ValueError('Invalid account identifier.')
    acc = SocialAccount.objects.filter(pk=acc_id, organization=org).first()
    if not acc:
        raise LookupError('Social account not found for this organization.')
    return acc


class AutomationRuleListView(views.APIView):
    """GET / POST /api/automation/rules/ scoped to organization."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        category = (request.query_params.get('category') or '').strip()
        rules = (
            AutomationRule.objects.filter(organization=org)
            .exclude(action_type='dm_flow')  # Comment-to-DM flows live on the Auto DM page
            .select_related('account')
            .prefetch_related('logs')
            .order_by('-created_at')
        )
        if category and category != 'All Triggers':
            rules = rules.filter(category__icontains=category)
        return Response(AutomationRuleSerializer(rules, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        org = resolve_user_organization(request.user)
        data = request.data.copy()
        raw_account = data.get('account')
        try:
            account_obj = _validate_org_account(org, raw_account)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except LookupError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_404_NOT_FOUND)

        if raw_account in ('', 'all', 'ALL'):
            data['account'] = None

        serializer = AutomationRuleSerializer(data=data)
        if serializer.is_valid():
            rule = serializer.save(organization=org, account=account_obj)
            return Response(AutomationRuleSerializer(rule).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class AutomationRuleDetailView(views.APIView):
    """GET / PATCH / DELETE /api/automation/rules/<int:pk>/ scoped to organization."""
    permission_classes = [permissions.IsAuthenticated]

    def _get_rule(self, org, pk):
        return AutomationRule.objects.filter(pk=pk, organization=org).select_related('account').first()

    def get(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = self._get_rule(org, pk)
        if not rule:
            return Response({'error': 'Rule not found'}, status=status.HTTP_404_NOT_FOUND)
        return Response(AutomationRuleSerializer(rule).data, status=status.HTTP_200_OK)

    def patch(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = self._get_rule(org, pk)
        if not rule:
            return Response({'error': 'Rule not found'}, status=status.HTTP_404_NOT_FOUND)

        data = request.data.copy()
        if 'account' in data:
            try:
                acc_obj = _validate_org_account(org, data.get('account'))
            except ValueError as exc:
                return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            except LookupError as exc:
                return Response({'error': str(exc)}, status=status.HTTP_404_NOT_FOUND)
            data['account'] = acc_obj.id if acc_obj else None

        serializer = AutomationRuleSerializer(rule, data=data, partial=True)
        if serializer.is_valid():
            updated = serializer.save()
            return Response(AutomationRuleSerializer(updated).data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = self._get_rule(org, pk)
        if not rule:
            return Response({'error': 'Rule not found'}, status=status.HTTP_404_NOT_FOUND)
        rule.delete()
        return Response({'success': True, 'message': 'Rule deleted successfully'}, status=status.HTTP_200_OK)


class ToggleAutomationRuleView(views.APIView):
    """POST /api/automation/rules/<int:pk>/toggle/ -> toggles active/paused state cleanly."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = AutomationRule.objects.filter(pk=pk, organization=org).first()
        if not rule:
            return Response({'error': 'Rule not found'}, status=status.HTTP_404_NOT_FOUND)

        rule.is_active = not rule.is_active
        rule.status = 'active' if rule.is_active else 'paused'
        rule.save()
        return Response({
            'id': rule.id,
            'name': rule.name,
            'is_active': rule.is_active,
            'status': rule.status,
            'message': f"Rule '{rule.name}' is now {'active' if rule.is_active else 'paused'}.",
        }, status=status.HTTP_200_OK)


class AutomationLogListView(views.APIView):
    """GET /api/automation/logs/ -> recent automation execution logs for organization."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        qs = (
            AutomationLog.objects.filter(organization=org)
            .select_related('automation_rule', 'account', 'comment')
            .order_by('-executed_at')
        )
        rule_id = request.query_params.get('rule')
        if rule_id and str(rule_id).isdigit():
            qs = qs.filter(automation_rule_id=int(rule_id))
        acc_id = request.query_params.get('account')
        if acc_id and str(acc_id).isdigit():
            qs = qs.filter(account_id=int(acc_id))
        log_status = (request.query_params.get('status') or '').strip().lower()
        if log_status and log_status != 'all':
            qs = qs.filter(status=log_status)

        return Response(AutomationLogSerializer(qs[:50], many=True).data, status=status.HTTP_200_OK)


# ============================================================ Comment-to-DM flows
import secrets as _secrets

import requests as _requests
from django.conf import settings as _settings
from django.http import HttpResponseRedirect, HttpResponseNotFound
from django.utils import timezone as _tz

from apps.comments.meta_comments_service import (
    MetaCommentGraphError,
    _is_demo,
    require_active_meta_token,
)
from apps.comments.models import Comment
from apps.social_accounts.meta_service import graph_base
from .dm_flow import (
    default_flow,
    flow_stats,
    handle_postback,
    merged_flow,
    start_flow,
    subscribe_account_webhooks,
    validate_flow,
)
from .models import DMFlowRun


def _post_previews(rule):
    """Thumbnail/caption of the posts a flow is limited to (saved when the flow was set up)."""
    saved = (rule.flow or {}).get('post_previews') if isinstance(rule.flow, dict) else None
    by_id = {str(p.get('id')): p for p in (saved or []) if isinstance(p, dict) and p.get('id')}
    return [by_id.get(str(pid)) or {'id': str(pid)} for pid in (rule.post_ids or [])]


def _clean_previews(raw, post_ids):
    out = []
    wanted = {str(p) for p in post_ids}
    for p in raw or []:
        if not isinstance(p, dict) or str(p.get('id') or '') not in wanted:
            continue
        image = str(p.get('image') or '')
        out.append({
            'id': str(p['id']),
            'image': image if image.startswith(('http://', 'https://', '/')) else '',
            'caption': str(p.get('caption') or '')[:140],
            'permalink': str(p.get('permalink') or '') if str(p.get('permalink') or '').startswith('https://') else '',
            'type': str(p.get('type') or '')[:20],
            'timestamp': str(p.get('timestamp') or '')[:40],
        })
    return out


def _flow_payload(rule):
    acc = rule.account
    flow = merged_flow(rule)
    flow.pop('post_previews', None)
    return {
        'id': rule.id,
        'name': rule.name,
        'is_active': bool(rule.is_active and rule.status == 'active'),
        'keywords': rule.keywords or [],
        'post_ids': rule.post_ids or [],
        'posts': _post_previews(rule),
        'flow': flow,
        'account': {
            'id': acc.id, 'platform': acc.platform, 'username': acc.username,
            'display_name': acc.display_name, 'profile_picture_url': acc.profile_picture_url,
        } if acc else None,
        'stats': flow_stats(rule),
        'created_at': rule.created_at,
        'updated_at': rule.updated_at,
    }


def _subscribe_for(rule, org):
    accounts = [rule.account] if rule.account else list(SocialAccount.objects.filter(
        organization=org, is_active=True, platform__in=('instagram', 'facebook')).exclude(status='disconnected'))
    results = [subscribe_account_webhooks(a) for a in accounts if a]
    ok = bool(results) and all(r[0] for r in results)
    return ok, '; '.join(r[1] for r in results if not r[0]) or 'Subscribed.'


def _clean_keywords(raw):
    if isinstance(raw, str):
        raw = raw.split(',')
    out = []
    for k in raw or []:
        k = str(k).strip().lower()
        if k and k not in out:
            out.append(k[:60])
    return out[:20]


def _apply_flow_data(rule, data, org):
    errors = []
    old_previews = (rule.flow.get('post_previews') if isinstance(rule.flow, dict) else None) or []
    if 'name' in data:
        rule.name = (str(data.get('name') or '').strip() or 'Comment to DM')[:255]
    all_accounts = False
    if 'account_id' in data:
        raw = data.get('account_id')
        if raw in (None, '', 'all') and current_scope() is not None:
            errors.append('Choose one of your accounts for this flow.')
        elif raw in (None, '', 'all'):
            all_accounts = True          # runs on every connected Instagram/Facebook account
            rule.account = None
            rule.post_ids = []
        else:
            acc = SocialAccount.objects.filter(pk=raw, organization=org).first()
            if not acc:
                errors.append('Choose which account this flow runs on.')
            rule.account = acc
    if 'keywords' in data:
        rule.keywords = _clean_keywords(data.get('keywords'))
        rule.trigger_keyword = ', '.join(rule.keywords)
    if 'post_ids' in data and not all_accounts:
        rule.post_ids = [str(p) for p in (data.get('post_ids') or []) if str(p).strip()][:50]
    if 'flow' in data and isinstance(data.get('flow'), dict):
        merged = default_flow()
        for key, val in data['flow'].items():
            if isinstance(val, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **val}
            elif key in merged:
                merged[key] = val
        f = merged['link_dm'].get('file')
        if isinstance(f, dict) and f.get('path'):
            p = str(f['path'])
            if not p.startswith('dm_files/') or '..' in p or '\\' in p:
                errors.append('That attached file is not valid. Please upload it again.')
                merged['link_dm']['file'] = None
            else:
                merged['link_dm']['file'] = {k: f.get(k) for k in ('path', 'name', 'kind', 'size')}
        else:
            merged['link_dm']['file'] = None
        rule.flow = merged
    if 'post_ids' in data or 'post_previews' in data or 'flow' in data:
        flow_data = dict(rule.flow or {})
        if 'post_previews' in data:
            flow_data['post_previews'] = _clean_previews(data.get('post_previews'), rule.post_ids or [])
        else:
            flow_data['post_previews'] = _clean_previews(old_previews, rule.post_ids or [])
        rule.flow = flow_data
    if not rule.keywords:
        errors.append('Add at least one keyword people will comment (for example: link).')
    if not rule.account_id and current_scope() is not None:
        if 'Choose one of your accounts for this flow.' not in errors:
            errors.append('Choose one of your accounts for this flow.')
    elif not rule.account_id and not SocialAccount.objects.filter(
            organization=org, is_active=True, platform__in=('instagram', 'facebook')).exists():
        errors.append('Connect an Instagram or Facebook account first.')
    errors += validate_flow(merged_flow(rule))
    return errors


def _parse_rate_limit(raw, default: int = 60) -> int:
    """Hourly rate limit from user input: bad values fall back to the default, clamped to 1-500."""
    try:
        val = int(float(str(raw).strip())) if raw not in (None, '') else default
    except (TypeError, ValueError):
        val = default
    return max(1, min(500, val))


class DMFlowListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        rules = AutomationRule.objects.filter(organization=org, action_type='dm_flow').select_related('account').order_by('-created_at')
        acc = request.query_params.get('account')
        if acc:
            rules = rules.filter(account_id=acc)
        return Response({'results': [_flow_payload(r) for r in rules], 'defaults': default_flow()})

    def post(self, request):
        org = resolve_user_organization(request.user)
        rule = AutomationRule(
            organization=org, name='Comment to DM', category='Comment to DM',
            trigger_type='keyword_match', action_type='dm_flow', action_payload='',
            rate_limit_per_hour=_parse_rate_limit(request.data.get('rate_limit_per_hour'), default=60),
            is_active=parse_bool(request.data.get('is_active', True), default=True),
        )
        rule.status = 'active' if rule.is_active else 'paused'
        errors = _apply_flow_data(rule, request.data, org)
        if errors:
            return Response({'error': errors[0], 'errors': errors}, status=status.HTTP_400_BAD_REQUEST)
        rule.save()
        ok, note = _subscribe_for(rule, org)
        return Response({**_flow_payload(rule), 'webhook_subscribed': ok, 'webhook_note': note}, status=status.HTTP_201_CREATED)


class DMFlowDetailView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def _get(self, request, pk):
        org = resolve_user_organization(request.user)
        return org, AutomationRule.objects.filter(pk=pk, organization=org, action_type='dm_flow').select_related('account').first()

    def get(self, request, pk):
        _, rule = self._get(request, pk)
        if not rule:
            return Response({'error': 'Flow not found.'}, status=status.HTTP_404_NOT_FOUND)
        runs = DMFlowRun.objects.filter(rule=rule).order_by('-created_at')[:50]
        return Response({**_flow_payload(rule), 'runs': [{
            'id': r.id, 'username': r.commenter_username, 'comment': r.comment_text[:200],
            'stage': r.stage, 'stage_label': r.get_stage_display(), 'error': r.error,
            'is_test': r.is_test, 'created_at': r.created_at, 'public_reply': r.public_reply_text,
        } for r in runs]})

    def patch(self, request, pk):
        org, rule = self._get(request, pk)
        if not rule:
            return Response({'error': 'Flow not found.'}, status=status.HTTP_404_NOT_FOUND)
        if 'is_active' in request.data and len(request.data) == 1:
            rule.is_active = parse_bool(request.data['is_active'], default=rule.is_active)
            rule.status = 'active' if rule.is_active else 'paused'
            AutomationRule.objects.filter(pk=rule.pk).update(is_active=rule.is_active, status=rule.status)
            return Response(_flow_payload(rule))
        errors = _apply_flow_data(rule, request.data, org)
        if errors:
            return Response({'error': errors[0], 'errors': errors}, status=status.HTTP_400_BAD_REQUEST)
        if 'is_active' in request.data:
            rule.is_active = parse_bool(request.data['is_active'], default=rule.is_active)
            rule.status = 'active' if rule.is_active else 'paused'
        rule.save()
        return Response(_flow_payload(rule))

    put = patch

    def delete(self, request, pk):
        _, rule = self._get(request, pk)
        if not rule:
            return Response({'error': 'Flow not found.'}, status=status.HTTP_404_NOT_FOUND)
        rule.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DMFlowTestView(views.APIView):
    """Simulate the whole flow and return what the person would see, step by step.
    Demo accounts run end-to-end; real accounts only preview (nothing is sent)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        rule = AutomationRule.objects.filter(pk=pk, organization=org, action_type='dm_flow').select_related('account').first()
        if not rule:
            return Response({'error': 'Flow not found.'}, status=status.HTTP_404_NOT_FOUND)
        from .engine import rule_matches_comment
        flow = merged_flow(rule)
        text = (request.data.get('comment') or (rule.keywords or ['link'])[0]).strip()
        username = (request.data.get('username') or 'test_follower').strip().lstrip('@')
        fake = Comment(
            organization=org, social_account=rule.account, platform_comment_id=f'test_{_secrets.token_hex(6)}',
            post_id=(rule.post_ids or [''])[0], author_username=username, author_name=username,
            content=text, sentiment='neutral',
        )
        was_active, was_status = rule.is_active, rule.status
        rule.is_active, rule.status = True, 'active'  # test works on paused flows too (not saved)
        keyword_hit = rule_matches_comment(rule, fake)
        rule.is_active, rule.status = was_active, was_status
        steps = [{'kind': 'comment', 'from': username, 'text': text}]
        if not keyword_hit:
            return Response({'matched': False, 'steps': steps,
                             'note': f'"{text}" does not match the keywords: {", ".join(rule.keywords or [])}.'})
        pr = flow['public_reply']
        if pr.get('enabled') and pr.get('replies'):
            steps.append({'kind': 'public_reply', 'text': pr['replies'][0]})
        name = f'@{username}'
        if flow['opening_dm'].get('enabled', True):
            steps.append({'kind': 'dm', 'text': flow['opening_dm']['text'].replace('{username}', name), 'button': flow['opening_dm']['button']})
            steps.append({'kind': 'tap', 'text': flow['opening_dm']['button']})
        if flow['follow_gate'].get('enabled'):
            steps.append({'kind': 'dm', 'text': flow['follow_gate']['text'], 'button': flow['follow_gate']['button'], 'note': 'Only if they do not follow you yet'})
        link = flow['link_dm']
        has_file = isinstance(link.get('file'), dict) and link['file'].get('path')
        instant = not flow['opening_dm'].get('enabled', True)
        if link.get('url'):
            step = {'kind': 'dm', 'text': link['text'].replace('{username}', name), 'button': link['button'], 'url': link['url']}
            if has_file and instant:
                step['button2'] = link.get('file_button') or 'Send me the file'
            steps.append(step)
        elif link.get('text') and not (has_file and instant):
            steps.append({'kind': 'dm', 'text': link['text'].replace('{username}', name)})
        if has_file:
            if instant and link.get('url'):
                steps.append({'kind': 'tap', 'text': link.get('file_button') or 'Send me the file'})
            steps.append({'kind': 'file', 'text': link['file'].get('name') or 'file', 'file_kind': link['file'].get('kind')})

        sent = False
        if rule.account and _is_demo(rule.account):
            fake.save()
            run = start_flow(rule, fake, is_test=True)
            if flow['opening_dm'].get('enabled', True):
                handle_postback(rule.account, f'test_{username}', f'SSFLOW:{run.id}')
            fake.delete()  # keep test comments out of the Community inbox
            sent = True
        return Response({'matched': True, 'steps': steps, 'sent': sent,
                         'note': 'Ran end-to-end on the demo account.' if sent else
                                 'Preview only: nothing was sent. Comment the keyword on a real post to try it live.'})


class DMFlowPostsView(views.APIView):
    """Recent posts of an account, for the 'which post' picker."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        acc = SocialAccount.objects.filter(pk=request.query_params.get('account'), organization=org).first()
        if not acc:
            return Response({'results': []})
        posts = []
        if not _is_demo(acc):
            try:
                token = require_active_meta_token(acc)
                ext = acc.external_id or acc.account_id
                if acc.platform == 'instagram':
                    r = _requests.get(f'{graph_base(acc)}/{ext}/media', params={
                        'fields': 'id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,comments_count',
                        'limit': 24, 'access_token': token}, timeout=15)
                    for m in (r.json().get('data') or []) if r.ok else []:
                        posts.append({'id': m['id'], 'caption': (m.get('caption') or '')[:140],
                                      'image': m.get('thumbnail_url') or m.get('media_url') or '',
                                      'type': (m.get('media_type') or '').lower(), 'permalink': m.get('permalink'),
                                      'timestamp': m.get('timestamp'), 'comments': m.get('comments_count')})
                else:
                    r = _requests.get(f'{graph_base(acc)}/{ext}/posts', params={
                        'fields': 'id,message,full_picture,permalink_url,created_time', 'limit': 24,
                        'access_token': token}, timeout=15)
                    for m in (r.json().get('data') or []) if r.ok else []:
                        posts.append({'id': m['id'], 'caption': (m.get('message') or '')[:140],
                                      'image': m.get('full_picture') or '', 'type': 'post',
                                      'permalink': m.get('permalink_url'), 'timestamp': m.get('created_time')})
            except (MetaCommentGraphError, _requests.RequestException, ValueError):
                posts = []
        if not posts:
            from apps.content.models import PostTarget
            for t in PostTarget.objects.filter(account=acc, status='published').select_related('post').order_by('-published_at')[:24]:
                item = t.post.media_items.select_related('media_file').first()
                img = ''
                if item and item.media_file:
                    mf = item.media_file
                    img = mf.external_url or (request.build_absolute_uri(mf.file.url) if mf.file else '')
                posts.append({'id': t.external_post_id or f'post_{t.post_id}', 'caption': (t.post.caption_text or '')[:140],
                              'image': img, 'type': t.post.post_type, 'permalink': t.permalink,
                              'timestamp': t.published_at})
        return Response({'results': posts})


class DMFlowSetupView(views.APIView):
    """What still needs doing before flows can run live."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        accounts = SocialAccount.objects.filter(organization=org, is_active=True).select_related('oauth_credential')
        has_real = any(not _is_demo(a) for a in accounts)
        base = getattr(_settings, 'PUBLIC_BASE_URL', '')
        from .webhook_setup import STATUS as hook
        # Re-registering touches every workspace's subscriptions, so only admins may trigger it.
        from apps.accounts.permissions import is_workspace_admin
        if request.query_params.get('retry') == '1' and base and is_workspace_admin(request.user):
            from .webhook_setup import register_in_background
            register_in_background(base)
        real_accounts = [a for a in accounts if not _is_demo(a)]
        ig_real = [a for a in real_accounts if a.platform == 'instagram']
        def _account_scopes(acc):
            cred = getattr(acc, 'oauth_credential', None)
            return (cred.scopes if cred and cred.scopes else []) or []

        messaging_perm_granted = bool(ig_real) and any(
            any(p in _account_scopes(a) for p in ('instagram_manage_messages', 'instagram_business_manage_messages'))
            for a in ig_real
        )
        failed_runs = DMFlowRun.objects.filter(organization=org, stage='failed', is_test=False).order_by('-id')
        last_error = failed_runs.values_list('error', flat=True).first() or ''
        real_runs = DMFlowRun.objects.filter(organization=org, is_test=False).exclude(dm_sent_at__isnull=True)
        dm_ok = real_runs.exists() and not (last_error and failed_runs.filter(
            id__gt=real_runs.order_by('-id').values_list('id', flat=True).first() or 0).exists())
        return Response({
            'demo_only': not has_real,
            'messaging_enabled': str(__import__('os').getenv('META_ENABLE_MESSAGING', 'False')).lower() in ('1', 'true', 'yes'),
            'messaging_permission_granted': messaging_perm_granted if ig_real else True,
            'webhook_token_set': bool(getattr(_settings, 'META_WEBHOOK_VERIFY_TOKEN', '')),
            'public_base_url': base,
            'public_address_temporary': bool(getattr(_settings, 'PUBLIC_BASE_URL_IS_TEMPORARY', False)),
            'webhook_url': f'{base}/api/comments/webhook/meta/' if base else '',
            'webhook_state': hook.get('state'),
            # Filter global results dict strictly to this workspace's own accounts/keys.
            'webhook_accounts': {
                k: v for k, v in (hook.get('accounts') or {}).items()
                if k in {a.username or str(a.id) for a in accounts}
            },
            'webhook_results': {
                k: v for k, v in (hook.get('results') or {}).items()
                if k in {a.username or str(a.id) for a in accounts} or k in {'instagram', 'facebook'}
            } if is_workspace_admin(request.user) else {},
            'last_error': last_error,
            'dm_ok': dm_ok,
            # Button taps arrive only by webhook; without it, the link must go in the first DM.
            'button_taps_supported': hook.get('state') == 'registered',
        })


class DMFlowLinkRedirectView(views.APIView):
    """Tracked link: counts the open, then sends the person to the real URL."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request, token):
        run = DMFlowRun.objects.filter(token=token).select_related('rule').first()
        if not run:
            return HttpResponseNotFound('Link not found')
        raw_url = (merged_flow(run.rule)['link_dm'].get('url') or '/').strip()
        try:
            url = validate_public_http_url(raw_url, allow_relative=True) or '/'
        except ValueError:
            url = '/'
        if not run.link_opened_at:
            DMFlowRun.objects.filter(pk=run.pk).update(link_opened_at=_tz.now(), stage='link_opened')
        return HttpResponseRedirect(url)


class DMFlowFileUploadView(views.APIView):
    """Upload a file (PDF, image, video, audio) that a DM flow sends to people.
    Stored under media/dm_files/; returns the info saved in flow.link_dm.file."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        import os as _os
        import uuid as _uuid
        from django.core.files.storage import default_storage
        from .dm_flow import FILE_KINDS, FILE_MAX_BYTES

        resolve_user_organization(request.user)
        up = request.FILES.get('file')
        if not up:
            return Response({'error': 'Choose a file to upload.'}, status=status.HTTP_400_BAD_REQUEST)
        name = _os.path.basename(up.name or 'file')
        ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
        kind = FILE_KINDS.get(ext)
        if not kind:
            return Response({'error': 'Instagram DMs accept PDF, JPG/PNG images, MP4/MOV videos and MP3/M4A/WAV audio.'},
                            status=status.HTTP_400_BAD_REQUEST)
        limit = FILE_MAX_BYTES[kind]
        if up.size > limit:
            return Response({'error': f'This {kind} is too big for Instagram ({up.size // (1024 * 1024)} MB). '
                                      f'Max {limit // (1024 * 1024)} MB.'}, status=status.HTTP_400_BAD_REQUEST)
        data = up
        save_ext = ext
        if kind == 'image' and ext not in ('jpg', 'jpeg', 'png'):
            # Instagram only accepts JPG/PNG in DMs: convert (e.g. WEBP -> JPG)
            try:
                from io import BytesIO
                from PIL import Image
                from django.core.files.base import ContentFile
                img = Image.open(up).convert('RGB')
                buf = BytesIO()
                img.save(buf, 'JPEG', quality=90)
                data = ContentFile(buf.getvalue())
                save_ext = 'jpg'
            except Exception:  # noqa: BLE001
                return Response({'error': 'Could not read this image. Please upload a JPG or PNG.'},
                                status=status.HTTP_400_BAD_REQUEST)
        # Keep the real file name: Instagram shows it to the person in the chat
        from django.utils.text import get_valid_filename
        stem = name.rsplit('.', 1)[0] if '.' in name else name
        stem = (get_valid_filename(stem) or 'file')[:80]
        path = default_storage.save(f'dm_files/{_uuid.uuid4().hex[:12]}/{stem}.{save_ext}', data)
        size = default_storage.size(path)
        return Response({
            'path': path, 'name': name, 'kind': kind, 'size': size,
            'url': request.build_absolute_uri(default_storage.url(path)),
        }, status=status.HTTP_201_CREATED)


# ---------------------------------------------------------------- "Why didn't I get a DM?" activity
def _friendly_dm_error(raw):
    low = (raw or '').lower()
    if not raw:
        return ''
    if 'instagram_manage_messages' in low or 'pages_messaging' in low or 'messaging' in low and 'permission' in low:
        return ("Meta hasn't allowed this app to send DMs yet. In your Meta app, add the "
                "instagram_manage_messages permission (Advanced Access) and connect the account again.")
    if 'development mode' in low or 'app role' in low or 'not a test user' in low or '(#10)' in low or 'code 10' in low:
        return ("Your Meta app is in Development mode, so Instagram only lets it DM people who have a role in the "
                "app (Admin, Developer or Instagram Tester). Add the account you test with as a tester, or make the app Live.")
    if '7 days' in low or 'outside of allowed window' in low or 'allowed window' in low:
        return 'Instagram only allows a private reply within 7 days of the comment.'
    if 'already' in low and 'reply' in low:
        return 'Instagram allows only one private reply per comment, and this comment already got one.'
    if 'not available' in low or 'cannot be reached' in low or 'no matching user' in low:
        return "Instagram couldn't deliver it to this person (their settings block messages from businesses)."
    return raw[:300]


def _explain_comment(rule, comment, run, keywords, flow):
    """(state, message) - why this comment did or didn't get the DM."""
    from datetime import timedelta
    if run:
        if run.stage == 'failed':
            return 'failed', _friendly_dm_error(run.error) or 'The DM could not be sent.'
        return 'sent', f'DM sent ✓ ({run.get_stage_display()})'
    posts = [str(p) for p in (rule.post_ids or [])]
    if posts and str(comment.post_id or '') not in posts:
        return 'skipped', 'Comment is on a different post than the one this flow is for.'
    when = comment.external_created_at or comment.created_at
    if rule.created_at and when and when < rule.created_at - timedelta(minutes=2):
        return 'skipped', 'This comment was made before the flow was created, so it is ignored.'
    text = (comment.content or '').lower()
    words = re.findall(r"[\w#@']+", text)
    if flow.get('match') == 'exact':
        hit = text.strip(' .!?') in keywords
    else:
        hit = any((kw in words) if ' ' not in kw else (kw in text) for kw in keywords)
    if not hit:
        return 'skipped', f'The comment doesn\'t contain the word "{keywords[0] if keywords else ""}".'
    if comment.sentiment == 'spam':
        return 'skipped', 'The comment looked like spam, so no DM was sent.'
    if not (rule.is_active and rule.status == 'active'):
        return 'skipped', 'The flow was paused when this comment came in.'
    if flow.get('once_per_user', True):
        return 'skipped', 'This person already got the DM for this post (one DM per person per post).'
    return 'skipped', 'No DM was sent for this comment.'


class DMFlowActivityView(views.APIView):
    """
    GET  /api/automation/dm-flows/<pk>/activity/  latest comments on the flow's post(s) and what happened.
    POST same URL: check Instagram for new comments right now, then return the activity.
    """
    permission_classes = [permissions.IsAuthenticated]

    def _rule(self, request, pk):
        org = resolve_user_organization(request.user)
        return AutomationRule.objects.filter(pk=pk, organization=org, action_type='dm_flow').select_related('account').first()

    def post(self, request, pk):
        rule = self._rule(request, pk)
        if not rule:
            return Response({'error': 'Flow not found.'}, status=status.HTTP_404_NOT_FOUND)
        from .poller import poll_dm_flow_comments
        if rule.is_active and rule.status == 'active':
            poll_dm_flow_comments(rule_ids=[rule.id])
        return self.get(request, pk)

    def get(self, request, pk):
        from datetime import timedelta
        from .engine import extract_rule_keywords
        from .poller import last_own_comment, poll_status
        rule = self._rule(request, pk)
        if not rule:
            return Response({'error': 'Flow not found.'}, status=status.HTTP_404_NOT_FOUND)
        flow = merged_flow(rule)
        keywords = extract_rule_keywords(rule)
        accounts = [rule.account] if rule.account_id else list(SocialAccount.objects.filter(
            organization=rule.organization, is_active=True, platform__in=('instagram', 'facebook')))
        acc_ids = [a.id for a in accounts if a]
        since = (rule.created_at or _tz.now()) - timedelta(days=1)
        comments = Comment.objects.filter(social_account_id__in=acc_ids, created_at__gte=since)
        if rule.post_ids:
            comments = comments.filter(post_id__in=[str(p) for p in rule.post_ids])
        comments = list(comments.order_by('-created_at')[:20])
        runs = {r.comment_id: r for r in DMFlowRun.objects.filter(rule=rule, comment__in=comments, is_test=False)}
        items = []
        for c in comments:
            state, message = _explain_comment(rule, c, runs.get(c.id), keywords, flow)
            items.append({'id': c.id, 'username': c.author_username or c.author_name, 'text': c.content[:200],
                          'post_id': c.post_id, 'at': c.external_created_at or c.created_at,
                          'state': state, 'message': message})
        checks, own = [], None
        for a in accounts:
            if not a:
                continue
            st = poll_status(a.id)
            if st:
                checks.append({'account': a.username, 'at': st.get('at'), 'ok': st.get('ok', True),
                               'error': _friendly_dm_error(st.get('error', '')) if st.get('error') else ''})
            o = last_own_comment(a.id)
            if o and (not rule.post_ids or o.get('post_id') in [str(p) for p in rule.post_ids]):
                if not own or (o.get('at') or '') > (own.get('at') or ''):
                    own = {**o, 'account': a.username}
        return Response({
            'items': items,
            'checks': checks,
            'own_comment': own,
            'demo': all(_is_demo(a) for a in accounts if a) if accounts else False,
        })
