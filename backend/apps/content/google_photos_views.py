from django.http import HttpResponse
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.accounts.permissions import resolve_user_organization
from . import google_photos_service as gp
from .models import GooglePhotosConnection
from .serializers import MediaAssetSerializer


class GooglePhotosStatusView(views.APIView):
    """GET /api/content/google-photos/status/"""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = resolve_user_organization(request.user)
        conn = GooglePhotosConnection.objects.filter(organization=org, user=request.user).first()
        connected = bool(conn and conn.status == 'connected')
        return Response({
            'configured': gp.is_configured(),
            'connected': connected,
            'google_email': conn.google_email if conn else '',
            'status': conn.status if conn else 'disconnected',
            'redirect_uri': gp.resolve_redirect_uri(request),
            'scope': gp.PHOTOSPICKER_SCOPES,
        })


class GooglePhotosConnectView(views.APIView):
    """POST /api/content/google-photos/connect/ -> returns Google OAuth URL for Picker scope."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        try:
            url = gp.build_auth_url(org.id, request.user.id, request=request)
            return Response({'auth_url': url, 'redirect_uri': gp.resolve_redirect_uri(request)})
        except gp.GooglePhotosError as exc:
            return Response({'error': str(exc), 'configured': False, 'redirect_uri': gp.resolve_redirect_uri(request)},
                            status=status.HTTP_400_BAD_REQUEST)


class GooglePhotosCallbackView(views.APIView):
    """GET /api/content/google-photos/callback/ -> handles OAuth redirect from Google."""
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        err = (request.query_params.get('error') or '').strip()
        if err:
            return HttpResponse(gp.callback_html_response(False, err), content_type='text/html')
        code = (request.query_params.get('code') or '').strip()
        state = (request.query_params.get('state') or '').strip()
        if not code or not state:
            return HttpResponse(gp.callback_html_response(False, 'Missing OAuth code or state.'), content_type='text/html')
        try:
            conn = gp.exchange_code_for_connection(code, state, request=request)
            return HttpResponse(
                gp.callback_html_response(True, 'Connected!', conn.google_email),
                content_type='text/html',
            )
        except Exception as exc:  # noqa: BLE001
            return HttpResponse(gp.callback_html_response(False, str(exc)), content_type='text/html')


class GooglePhotosDisconnectView(views.APIView):
    """POST /api/content/google-photos/disconnect/"""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        GooglePhotosConnection.objects.filter(organization=org, user=request.user).delete()
        return Response({'connected': False})


class GooglePhotosSessionCreateView(views.APIView):
    """POST /api/content/google-photos/sessions/ -> creates a new Google Photos Picker session."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        org = resolve_user_organization(request.user)
        conn = GooglePhotosConnection.objects.filter(organization=org, user=request.user).first()
        try:
            session = gp.create_picker_session(conn)
            return Response(session, status=status.HTTP_201_CREATED)
        except gp.GooglePhotosError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class GooglePhotosSessionDetailView(views.APIView):
    """GET /api/content/google-photos/sessions/<session_id>/ -> polls picker session & previews items."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, session_id):
        org = resolve_user_organization(request.user)
        conn = GooglePhotosConnection.objects.filter(organization=org, user=request.user).first()
        try:
            session = gp.get_picker_session(conn, session_id)
            items = []
            if session.get('media_items_set'):
                items = gp.list_picked_media_items(conn, session_id)
            return Response({**session, 'items': items})
        except gp.GooglePhotosError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class GooglePhotosSessionImportView(views.APIView):
    """POST /api/content/google-photos/sessions/<session_id>/import/ -> downloads RAW files into S3 + MediaAsset."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, session_id):
        org = resolve_user_organization(request.user)
        conn = GooglePhotosConnection.objects.filter(organization=org, user=request.user).first()
        item_ids = request.data.get('item_ids') or None
        pipeline_item_id = request.data.get('pipeline_item_id')
        try:
            assets = gp.import_picked_items(conn, org, request.user, session_id, item_ids=item_ids)
        except gp.GooglePhotosError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        # If called from a Content Factory pipeline card, attach the first imported RAW video/photo
        if pipeline_item_id and assets:
            from apps.factory.models import ContentPipelineItem
            pitem = ContentPipelineItem.objects.filter(pk=pipeline_item_id, organization=org).first()
            if pitem:
                vid = next((a for a in assets if a.file_type == 'video'), assets[0])
                pitem.raw_media = vid
                if pitem.status in ('idea', 'script'):
                    pitem.status = 'footage'
                pitem.save(update_fields=['raw_media', 'status', 'updated_at'])

        return Response({
            'imported_count': len(assets),
            'assets': MediaAssetSerializer(assets, many=True, context={'request': request}).data,
        }, status=status.HTTP_201_CREATED)
