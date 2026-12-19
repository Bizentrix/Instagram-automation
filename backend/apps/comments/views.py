from django.conf import settings
from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import resolve_user_organization
from apps.ai_assistant.gemini_service import (
    GeminiConfigError,
    GeminiRateLimitError,
    GeminiServiceError,
    generate_comment_reply,
)
from apps.automation.models import AutomationLog
from apps.social_accounts.models import SocialAccount
from .meta_comments_service import (
    MetaCommentGraphError,
    delete_comment_on_meta,
    hide_comment_on_meta,
    parse_meta_webhook_events,
    post_comment_reply_on_meta,
    verify_meta_webhook_signature,
)
from .models import AIReplySuggestion, Comment, CommentReply
from .serializers import AIReplySuggestionSerializer, CommentSerializer
from .sync_service import (
    get_org_brand_voice_dict,
    ingest_incoming_comment,
    sync_comments_for_account,
)


def _compute_assistant_metrics(org):
    all_comments = Comment.objects.filter(organization=org, social_account__is_active=True).exclude(social_account__status='disconnected')
    total = all_comments.count()
    positive_count = all_comments.filter(sentiment='positive').count()
    inquiry_count = all_comments.filter(sentiment='inquiry').count()
    spam_count = all_comments.filter(sentiment='spam').count()
    hidden_count = all_comments.filter(Q(is_hidden=True) | Q(status__in=['hidden', 'deleted'])).count()
    drafted_or_replied = (
        all_comments.filter(Q(status='replied') | Q(ai_suggestions__isnull=False)).distinct().count()
    )
    auto_shield_runs = AutomationLog.objects.filter(
        organization=org,
        status='success',
        action_taken__in=['hide_comment', 'delete_comment'],
    ).count()

    pos_pct = round((positive_count / total) * 100.0, 1) if total > 0 else 0.0
    inq_pct = round((inquiry_count / total) * 100.0, 1) if total > 0 else 0.0
    cov_pct = round((drafted_or_replied / total) * 100.0, 1) if total > 0 else 0.0

    return {
        'total_comments': total,
        'positive_count': positive_count,
        'positive_pct': pos_pct,
        'inquiry_count': inquiry_count,
        'inquiry_pct': inq_pct,
        'spam_count': spam_count,
        'hidden_count': hidden_count,
        'drafted_or_replied': drafted_or_replied,
        'draft_coverage_pct': cov_pct,
        'shield_blocked_count': max(hidden_count, auto_shield_runs),
    }


class SuggestionAlreadyHandled(ValueError):
    """The suggestion was already sent/rejected or is being sent by another request."""


def _dispatch_suggestion_reply(suggestion: AIReplySuggestion, user, override_text: str = ''):
    final_text = (override_text or suggestion.edited_text or suggestion.suggested_text or '').strip()
    if not final_text:
        raise ValueError('Reply text cannot be empty.')

    # Atomically claim the suggestion so a double-click or a concurrent "Approve all"
    # can never post the same public reply twice.
    claimed = AIReplySuggestion.objects.filter(
        pk=suggestion.pk, status__in=('pending', 'failed'),
    ).update(status='sending', updated_at=timezone.now())
    if not claimed:
        raise SuggestionAlreadyHandled('This reply was already sent, rejected, or is being sent right now.')

    comment = suggestion.comment
    account = suggestion.account or comment.social_account
    try:
        external_reply_id = post_comment_reply_on_meta(
            account,
            comment.platform_comment_id,
            final_text,
        )
    except Exception as exc:
        if not isinstance(exc, MetaCommentGraphError):
            AIReplySuggestion.objects.filter(pk=suggestion.pk, status='sending').update(
                status='failed', error_message=str(exc)[:500], updated_at=timezone.now(),
            )
            raise
        suggestion.status = 'failed'
        suggestion.error_message = exc.message
        suggestion.reviewed_by = user
        suggestion.save(update_fields=['status', 'error_message', 'reviewed_by', 'updated_at'])
        raise

    reply_obj = CommentReply.objects.create(
        organization=comment.organization,
        comment=comment,
        author=user,
        reply_text=final_text,
        external_reply_id=external_reply_id,
        is_ai_generated=True,
        is_approved=True,
    )
    comment.is_read = True
    comment.status = 'replied'
    comment.save(update_fields=['is_read', 'status', 'updated_at'])

    suggestion.edited_text = final_text
    suggestion.status = 'sent'
    suggestion.reviewed_by = user
    suggestion.sent_at = timezone.now()
    suggestion.error_message = ''
    suggestion.save()
    return reply_obj, suggestion


class CommentListView(views.APIView):
    """
    GET /api/comments/
    Unified inbox query supporting filters: `sentiment`, `status`, `account`, `platform`, `search`.
    Returns `{ results, counts }`.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        base_qs = (
            Comment.objects.filter(organization=org, social_account__is_active=True)
            .exclude(social_account__status='disconnected')
            .exclude(status='deleted')
            .select_related('social_account', 'content_post')
            .prefetch_related('replies', 'ai_suggestions', 'content_post__media_items__media_file')
            .order_by('-created_at')
        )

        account_param = (request.query_params.get('account') or '').strip()
        if account_param and account_param.lower() != 'all':
            try:
                acc_id = int(account_param)
            except ValueError:
                return Response({'error': 'Invalid account ID.'}, status=status.HTTP_400_BAD_REQUEST)
            acc = SocialAccount.objects.filter(pk=acc_id, organization=org).first()
            if not acc:
                return Response({'error': 'Social account not found for this organization.'}, status=status.HTTP_404_NOT_FOUND)
            base_qs = base_qs.filter(social_account=acc)

        platform_param = (request.query_params.get('platform') or '').strip().lower()
        if platform_param and platform_param != 'all':
            base_qs = base_qs.filter(social_account__platform=platform_param)

        search_q = (request.query_params.get('search') or request.query_params.get('q') or '').strip()
        if search_q:
            base_qs = base_qs.filter(
                Q(content__icontains=search_q)
                | Q(author_name__icontains=search_q)
                | Q(author_username__icontains=search_q)
                | Q(post_title__icontains=search_q)
            )

        active_qs = base_qs.filter(is_hidden=False)
        counts = {
            'all': active_qs.count(),
            'unread': active_qs.filter(status='unread').count(),
            'positive': active_qs.filter(sentiment='positive').count(),
            'inquiry': active_qs.filter(sentiment='inquiry').count(),
            'spam': base_qs.filter(sentiment='spam').count(),
            'neutral': active_qs.filter(sentiment='neutral').count(),
            'replied': active_qs.filter(status='replied').count(),
            'hidden': base_qs.filter(is_hidden=True).count(),
        }

        filtered = base_qs
        status_param = (request.query_params.get('status') or '').strip().lower()
        sentiment_param = (request.query_params.get('sentiment') or 'all').strip().lower()

        if status_param == 'hidden':
            filtered = filtered.filter(is_hidden=True)
        elif status_param == 'unread':
            filtered = filtered.filter(is_hidden=False, status='unread')
        elif status_param == 'replied':
            filtered = filtered.filter(is_hidden=False, status='replied')
        elif sentiment_param != 'spam':
            filtered = filtered.filter(is_hidden=False)

        if sentiment_param and sentiment_param != 'all':
            filtered = filtered.filter(sentiment=sentiment_param)

        serializer = CommentSerializer(filtered[:150], many=True)
        return Response({'results': serializer.data, 'counts': counts}, status=status.HTTP_200_OK)


class CommentSyncView(views.APIView):
    """
    POST /api/comments/sync/
    Polls comments from Meta Graph API for connected accounts in this organization,
    classifies sentiment via Gemini, and runs matching AutomationRules.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        raw_acc = request.data.get('account') if request.data else None
        qs = SocialAccount.objects.filter(organization=org, is_active=True).exclude(status__in=['disconnected', 'expired'])

        if raw_acc and str(raw_acc).lower() != 'all':
            try:
                acc_id = int(raw_acc)
            except (TypeError, ValueError):
                return Response({'error': 'Invalid account ID.'}, status=status.HTTP_400_BAD_REQUEST)
            acc = qs.filter(pk=acc_id).first()
            if not acc:
                return Response({'error': 'Connected account not found for this organization.'}, status=status.HTTP_404_NOT_FOUND)
            accounts = [acc]
        else:
            accounts = list(qs.order_by('id'))

        generate_drafts = bool(request.data.get('generate_drafts')) if request.data else False
        results = []
        new_total = 0
        auto_total = 0
        for acc in accounts:
            res = sync_comments_for_account(acc, generate_pending_draft=generate_drafts)
            results.append(res)
            new_total += res.get('new_comments', 0)
            auto_total += res.get('automation_runs', 0)

        return Response({
            'accounts_processed': len(results),
            'new_comments': new_total,
            'automation_runs': auto_total,
            'results': results,
        }, status=status.HTTP_200_OK)


@method_decorator(csrf_exempt, name='dispatch')
class MetaCommentWebhookView(views.APIView):
    """
    Meta Graph API Webhook endpoint for real-time Instagram & Facebook comments.
    GET  -> verifies `hub.verify_token` and echoes `hub.challenge`
    POST -> validates `X-Hub-Signature-256` with `META_APP_SECRET`, ingests comments,
            classifies via Gemini, and triggers matching AutomationRules.
    """
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        mode = request.query_params.get('hub.mode')
        token = request.query_params.get('hub.verify_token') or ''
        challenge = request.query_params.get('hub.challenge') or ''
        expected_token = (getattr(settings, 'META_WEBHOOK_VERIFY_TOKEN', '') or '').strip()

        if mode == 'subscribe' and expected_token and token == expected_token:
            return HttpResponse(challenge, content_type='text/plain', status=200)
        return Response({'error': 'Webhook verification failed.'}, status=status.HTTP_403_FORBIDDEN)

    def post(self, request):
        secret = (getattr(settings, 'META_APP_SECRET', '') or '').strip()
        if not secret:
            return Response(
                {'error': 'META_APP_SECRET is not configured for webhook signature validation.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        sig_header = request.META.get('HTTP_X_HUB_SIGNATURE_256', '')
        if not verify_meta_webhook_signature(request.body, sig_header):
            return Response({'error': 'Invalid X-Hub-Signature-256 signature.'}, status=status.HTTP_403_FORBIDDEN)

        events = parse_meta_webhook_events(request.data)
        ingested = 0
        auto_runs = 0
        for ev in events:
            account = (
                SocialAccount.objects.filter(
                    platform=ev['platform'],
                    is_active=True,
                )
                .exclude(status__in=['disconnected', 'expired'])
                .filter(Q(external_id=ev['account_ext_id']) | Q(account_id=ev['account_ext_id']))
                .first()
            )
            if not account:
                continue
            _, created, logs = ingest_incoming_comment(account, ev, generate_pending_draft=False)
            if created:
                ingested += 1
            auto_runs += len(logs)

        # Button taps inside our DMs (Comment-to-DM flows)
        from apps.automation.dm_flow import handle_postback, parse_messaging_events
        postbacks = 0
        for pb in parse_messaging_events(request.data):
            acc = (
                SocialAccount.objects.filter(is_active=True)
                .filter(Q(external_id=pb['account_ext_id']) | Q(account_id=pb['account_ext_id'])
                        | Q(linked_page_id=pb['account_ext_id']))
                .order_by('-platform' if pb['platform'] == 'instagram' else 'platform')
            )
            for candidate in acc:
                if handle_postback(candidate, pb['sender_id'], pb['payload']):
                    postbacks += 1
                    break

        return Response({'status': 'ok', 'ingested': ingested, 'automation_runs': auto_runs,
                         'postbacks': postbacks}, status=status.HTTP_200_OK)


class ReplyCommentView(views.APIView):
    """
    POST /api/comments/<int:pk>/reply/
    Dispatches reply via Meta Graph API first, then persists CommentReply and marks Comment replied.
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        comment = Comment.objects.filter(pk=pk, organization=org).select_related('social_account').first()
        if not comment:
            return Response({'error': 'Comment not found for this organization.'}, status=status.HTTP_404_NOT_FOUND)

        reply_text = (request.data.get('reply_text') or request.data.get('text') or '').strip()
        if not reply_text:
            return Response({'error': 'Reply text is required.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            external_reply_id = post_comment_reply_on_meta(
                comment.social_account,
                comment.platform_comment_id,
                reply_text,
            )
        except MetaCommentGraphError as exc:
            return Response({'error': exc.message, 'code': exc.code}, status=exc.status_code)

        CommentReply.objects.create(
            organization=org,
            comment=comment,
            author=request.user,
            reply_text=reply_text,
            external_reply_id=external_reply_id,
            is_ai_generated=bool(request.data.get('is_ai_generated', False)),
            is_approved=True,
        )
        comment.is_read = True
        comment.status = 'replied'
        comment.save(update_fields=['is_read', 'status', 'updated_at'])

        # Mark any open pending AI suggestion as sent if manually replied
        comment.ai_suggestions.filter(status='pending').update(
            status='sent',
            sent_at=timezone.now(),
            reviewed_by=request.user,
        )

        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class HideCommentView(views.APIView):
    """POST /api/comments/<int:pk>/hide/ -> hides comment via Meta Graph API and updates status."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        comment = Comment.objects.filter(pk=pk, organization=org).select_related('social_account').first()
        if not comment:
            return Response({'error': 'Comment not found for this organization.'}, status=status.HTTP_404_NOT_FOUND)

        try:
            hide_comment_on_meta(comment.social_account, comment.platform_comment_id)
        except MetaCommentGraphError as exc:
            return Response({'error': exc.message, 'code': exc.code}, status=exc.status_code)

        comment.is_hidden = True
        comment.status = 'hidden'
        comment.save(update_fields=['is_hidden', 'status', 'updated_at'])
        return Response(CommentSerializer(comment).data, status=status.HTTP_200_OK)


class CommentPostPreviewsView(views.APIView):
    """
    GET /api/comments/post-previews/?comment_ids=1,2,3
    The post each comment was made on (picture, caption, link), keyed by post_id.
    """
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from .meta_comments_service import get_post_preview
        org = resolve_user_organization(request.user)
        ids = [int(x) for x in str(request.query_params.get('comment_ids') or '').split(',') if x.strip().isdigit()][:60]
        out = {}
        comments = (Comment.objects.filter(organization=org, pk__in=ids)
                    .select_related('social_account', 'content_post'))
        for c in comments:
            pid = str(c.post_id or '')
            if not pid or pid in out:
                continue
            preview = get_post_preview(c.social_account, pid) or {}
            if preview.get('missing'):
                out[pid] = preview
                continue
            if not preview.get('image') and c.content_post:
                item = c.content_post.media_items.select_related('media_file').first()
                mf = item.media_file if item else None
                if mf:
                    img = (mf.thumbnail.url if mf.thumbnail else '') or (mf.file.url if mf.file else '') or mf.external_url
                    preview = {**preview, 'image': img}
                if not preview.get('caption'):
                    preview['caption'] = (c.content_post.caption_text or '')[:300]
            if not preview.get('caption') and c.post_title and c.post_title not in ('Instagram Post', 'Facebook Post'):
                preview['caption'] = c.post_title
            out[pid] = {'id': pid, **preview}
        return Response({'posts': out})

    def post(self, request):
        """POST {comment_ids: [...]} -> for posts a GET reported missing, re-check with Meta and,
        if they are really gone, remove their comments and Auto DM flows."""
        from .meta_comments_service import get_post_preview
        org = resolve_user_organization(request.user)
        raw = request.data.get('comment_ids') or []
        if isinstance(raw, str):
            raw = raw.split(',')
        ids = [int(x) for x in raw if str(x).strip().isdigit()][:60]
        removed = []
        seen = set()
        for c in Comment.objects.filter(organization=org, pk__in=ids).select_related('social_account'):
            pid = str(c.post_id or '')
            if not pid or pid in seen:
                continue
            seen.add(pid)
            cached = get_post_preview(c.social_account, pid)
            if not cached.get('missing'):
                continue  # only posts already reported missing
            fresh = get_post_preview(c.social_account, pid, cleanup=True, use_cache=False)
            if fresh.get('missing'):
                removed.append(pid)
        return Response({'removed_posts': removed})


class DeleteCommentView(views.APIView):
    """DELETE /api/comments/<int:pk>/ or POST /api/comments/<int:pk>/delete/ -> deletes via Meta Graph API."""
    permission_classes = [permissions.IsAuthenticated]

    def _handle_delete(self, request, pk):
        org = resolve_user_organization(request.user)
        comment = Comment.objects.filter(pk=pk, organization=org).select_related('social_account').first()
        if not comment:
            return Response({'error': 'Comment not found for this organization.'}, status=status.HTTP_404_NOT_FOUND)

        try:
            delete_comment_on_meta(comment.social_account, comment.platform_comment_id)
        except MetaCommentGraphError as exc:
            return Response({'error': exc.message, 'code': exc.code}, status=exc.status_code)

        comment.is_hidden = True
        comment.status = 'deleted'
        comment.save(update_fields=['is_hidden', 'status', 'updated_at'])
        return Response({'success': True, 'id': comment.id, 'status': 'deleted'}, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        return self._handle_delete(request, pk)

    def post(self, request, pk):
        return self._handle_delete(request, pk)


class CommentSuggestReplyView(views.APIView):
    """POST /api/comments/<int:pk>/suggest-reply/ -> generates Gemini brand-tone suggestion & persists AIReplySuggestion."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        comment = Comment.objects.filter(pk=pk, organization=org).select_related('social_account').first()
        if not comment:
            return Response({'error': 'Comment not found for this organization.'}, status=status.HTTP_404_NOT_FOUND)

        bvs = get_org_brand_voice_dict(org)
        try:
            suggested = generate_comment_reply(
                comment_text=comment.content,
                brand_voice=bvs.get('brand_prompt', ''),
                brand_voice_settings=bvs,
                post_title=comment.post_title,
                author_name=comment.author_name,
                sentiment=comment.sentiment,
            )
        except GeminiRateLimitError as exc:
            return Response({'error': str(exc), 'code': 'rate_limited', 'retry_after': 30}, status=status.HTTP_429_TOO_MANY_REQUESTS)
        except GeminiConfigError as exc:
            return Response({'error': str(exc), 'code': 'ai_unconfigured'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except GeminiServiceError as exc:
            return Response({'error': str(exc), 'code': 'ai_error'}, status=status.HTTP_502_BAD_GATEWAY)

        suggestion = AIReplySuggestion.objects.filter(
            organization=org,
            comment=comment,
            status='pending',
        ).first()
        if suggestion:
            suggestion.suggested_text = suggested
            suggestion.tone_used = bvs.get('tone', 'Brand Voice')
            suggestion.save(update_fields=['suggested_text', 'tone_used', 'updated_at'])
        else:
            suggestion = AIReplySuggestion.objects.create(
                organization=org,
                comment=comment,
                account=comment.social_account,
                suggested_text=suggested,
                tone_used=bvs.get('tone', 'Brand Voice'),
                status='pending',
            )

        return Response({
            'reply': suggested,
            'suggested_reply': suggested,
            'suggestion': AIReplySuggestionSerializer(suggestion).data,
        }, status=status.HTTP_200_OK)


class AISuggestionListView(views.APIView):
    """GET /api/comments/ai-suggestions/ -> lists AIReplySuggestion drafts + real Comment metrics."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        req_status = (request.query_params.get('status') or 'pending').strip().lower()
        qs = (
            AIReplySuggestion.objects.filter(organization=org)
            .select_related('comment', 'account')
            .order_by('-created_at')
        )
        if req_status and req_status != 'all':
            qs = qs.filter(status=req_status)

        metrics = _compute_assistant_metrics(org)
        metrics['pending_count'] = AIReplySuggestion.objects.filter(organization=org, status='pending').count()

        return Response({
            'metrics': metrics,
            'suggestions': AIReplySuggestionSerializer(qs[:100], many=True).data,
        }, status=status.HTTP_200_OK)


class AISuggestionGenerateBatchView(views.APIView):
    """POST /api/comments/ai-suggestions/generate/ -> drafts brand-tone replies via Gemini for unreplied comments."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        bvs = get_org_brand_voice_dict(org)
        comments_qs = (
            Comment.objects.filter(organization=org, is_hidden=False, status='unread', social_account__is_active=True)
            .exclude(social_account__status='disconnected')
            .exclude(sentiment='spam')
            .filter(~Q(ai_suggestions__status='pending'))
            .select_related('social_account')
            .order_by('-created_at')[:10]
        )

        created_items = []
        for comment in comments_qs:
            try:
                reply_text = generate_comment_reply(
                    comment_text=comment.content,
                    brand_voice=bvs.get('brand_prompt', ''),
                    brand_voice_settings=bvs,
                    post_title=comment.post_title,
                    author_name=comment.author_name,
                    sentiment=comment.sentiment,
                )
            except GeminiRateLimitError as exc:
                return Response({'error': str(exc), 'code': 'rate_limited', 'retry_after': 30, 'generated_count': len(created_items)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
            except GeminiConfigError as exc:
                return Response({'error': str(exc), 'code': 'ai_unconfigured'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            except GeminiServiceError as exc:
                return Response({'error': str(exc), 'code': 'ai_error', 'generated_count': len(created_items)}, status=status.HTTP_502_BAD_GATEWAY)

            sugg = AIReplySuggestion.objects.create(
                organization=org,
                comment=comment,
                account=comment.social_account,
                suggested_text=reply_text,
                tone_used=bvs.get('tone', 'Brand Voice'),
                status='pending',
            )
            created_items.append(sugg)

        return Response({
            'generated_count': len(created_items),
            'suggestions': AIReplySuggestionSerializer(created_items, many=True).data,
        }, status=status.HTTP_200_OK)


class AISuggestionDetailView(views.APIView):
    """PATCH /api/comments/ai-suggestions/<int:pk>/ -> Edit draft text before approving."""
    permission_classes = [permissions.IsAuthenticated]

    def patch(self, request, pk):
        org = resolve_user_organization(request.user)
        suggestion = AIReplySuggestion.objects.filter(pk=pk, organization=org).select_related('comment', 'account').first()
        if not suggestion:
            return Response({'error': 'AI reply suggestion not found.'}, status=status.HTTP_404_NOT_FOUND)

        new_text = (request.data.get('edited_text') or request.data.get('suggested_text') or '').strip()
        if not new_text:
            return Response({'error': 'Edited reply text cannot be empty.'}, status=status.HTTP_400_BAD_REQUEST)

        suggestion.edited_text = new_text
        suggestion.save(update_fields=['edited_text', 'updated_at'])
        return Response(AIReplySuggestionSerializer(suggestion).data, status=status.HTTP_200_OK)


class AISuggestionApproveView(views.APIView):
    """POST /api/comments/ai-suggestions/<int:pk>/approve/ -> Approve & send reply via Meta Graph API."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        suggestion = (
            AIReplySuggestion.objects.filter(pk=pk, organization=org)
            .select_related('comment', 'account', 'comment__social_account')
            .first()
        )
        if not suggestion:
            return Response({'error': 'AI reply suggestion not found.'}, status=status.HTTP_404_NOT_FOUND)

        override_text = (request.data.get('reply_text') or request.data.get('edited_text') or '').strip() if request.data else ''
        try:
            _, updated = _dispatch_suggestion_reply(suggestion, request.user, override_text=override_text)
        except SuggestionAlreadyHandled as exc:
            return Response({'error': str(exc)}, status=status.HTTP_409_CONFLICT)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except MetaCommentGraphError as exc:
            return Response({'error': exc.message, 'code': exc.code}, status=exc.status_code)

        return Response(AIReplySuggestionSerializer(updated).data, status=status.HTTP_200_OK)


class AISuggestionRejectView(views.APIView):
    """POST /api/comments/ai-suggestions/<int:pk>/reject/ -> Reject/discard AI suggested reply."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        org = resolve_user_organization(request.user)
        suggestion = AIReplySuggestion.objects.filter(pk=pk, organization=org).select_related('comment', 'account').first()
        if not suggestion:
            return Response({'error': 'AI reply suggestion not found.'}, status=status.HTTP_404_NOT_FOUND)

        suggestion.status = 'rejected'
        suggestion.reviewed_by = request.user
        suggestion.save(update_fields=['status', 'reviewed_by', 'updated_at'])
        return Response(AIReplySuggestionSerializer(suggestion).data, status=status.HTTP_200_OK)


class AISuggestionApproveAllView(views.APIView):
    """POST /api/comments/ai-suggestions/approve-all/ -> Batch approve pending AI suggestions via Meta Graph API."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        pending_qs = (
            AIReplySuggestion.objects.filter(organization=org, status='pending')
            .select_related('comment', 'account', 'comment__social_account')
            .order_by('id')
        )

        approved = 0
        failed = 0
        errors = []
        for sugg in pending_qs:
            try:
                _dispatch_suggestion_reply(sugg, request.user)
                approved += 1
            except SuggestionAlreadyHandled:
                continue
            except (ValueError, MetaCommentGraphError) as exc:
                failed += 1
                errors.append({'id': sugg.id, 'error': str(exc)})

        status_code = status.HTTP_200_OK if approved > 0 or failed == 0 else status.HTTP_502_BAD_GATEWAY
        return Response({
            'approved_count': approved,
            'failed_count': failed,
            'errors': errors,
        }, status=status_code)
