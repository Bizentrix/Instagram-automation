from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import resolve_user_organization
from apps.social_accounts.models import SocialAccount
from .models import AutomationLog, AutomationRule
from .serializers import AutomationLogSerializer, AutomationRuleSerializer


def _validate_org_account(org, raw_account_id):
    if raw_account_id in (None, '', 'all', 'ALL'):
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


def _flow_payload(rule):
    acc = rule.account
    return {
        'id': rule.id,
        'name': rule.name,
        'is_active': bool(rule.is_active and rule.status == 'active'),
        'keywords': rule.keywords or [],
        'post_ids': rule.post_ids or [],
        'flow': merged_flow(rule),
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
    if 'name' in data:
        rule.name = (str(data.get('name') or '').strip() or 'Comment to DM')[:255]
    all_accounts = False
    if 'account_id' in data:
        raw = data.get('account_id')
        if raw in (None, '', 'all'):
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
    if not rule.keywords:
        errors.append('Add at least one keyword people will comment (for example: link).')
    if not rule.account_id and not SocialAccount.objects.filter(
            organization=org, is_active=True, platform__in=('instagram', 'facebook')).exists():
        errors.append('Connect an Instagram or Facebook account first.')
    errors += validate_flow(merged_flow(rule))
    return errors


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
            rate_limit_per_hour=int(request.data.get('rate_limit_per_hour') or 60),
            is_active=bool(request.data.get('is_active', True)),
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
            rule.is_active = bool(request.data['is_active'])
            rule.status = 'active' if rule.is_active else 'paused'
            AutomationRule.objects.filter(pk=rule.pk).update(is_active=rule.is_active, status=rule.status)
            return Response(_flow_payload(rule))
        errors = _apply_flow_data(rule, request.data, org)
        if errors:
            return Response({'error': errors[0], 'errors': errors}, status=status.HTTP_400_BAD_REQUEST)
        if 'is_active' in request.data:
            rule.is_active = bool(request.data['is_active'])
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
        accounts = SocialAccount.objects.filter(organization=org, is_active=True)
        has_real = any(not _is_demo(a) for a in accounts)
        base = getattr(_settings, 'PUBLIC_BASE_URL', '')
        from .webhook_setup import STATUS as hook
        if request.query_params.get('retry') == '1' and base:
            from .webhook_setup import register_in_background
            register_in_background(base)
        failed_runs = DMFlowRun.objects.filter(organization=org, stage='failed', is_test=False).order_by('-id')
        last_error = failed_runs.values_list('error', flat=True).first() or ''
        real_runs = DMFlowRun.objects.filter(organization=org, is_test=False).exclude(dm_sent_at__isnull=True)
        dm_ok = real_runs.exists() and not (last_error and failed_runs.filter(
            id__gt=real_runs.order_by('-id').values_list('id', flat=True).first() or 0).exists())
        return Response({
            'demo_only': not has_real,
            'messaging_enabled': str(__import__('os').getenv('META_ENABLE_MESSAGING', 'False')).lower() in ('1', 'true', 'yes'),
            'webhook_token_set': bool(getattr(_settings, 'META_WEBHOOK_VERIFY_TOKEN', '')),
            'public_base_url': base,
            'public_address_temporary': bool(getattr(_settings, 'PUBLIC_BASE_URL_IS_TEMPORARY', False)),
            'webhook_url': f'{base}/api/comments/webhook/meta/' if base else '',
            'webhook_state': hook.get('state'),
            'webhook_results': hook.get('results') or {},
            'webhook_accounts': hook.get('accounts') or {},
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
        url = merged_flow(run.rule)['link_dm'].get('url') or '/'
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
