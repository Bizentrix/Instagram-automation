from rest_framework import status, views, permissions
from rest_framework.response import Response
from rest_framework_simplejwt.tokens import RefreshToken
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from .models import Organization, UserProfile, TeamMember, BrandVoiceSettings
from .permissions import is_workspace_admin, resolve_user_organization
from .security_utils import parse_bool, validate_public_http_url
from .serializers import (
    UserSerializer,
    RegisterSerializer,
    OrganizationSerializer,
    TeamMemberSerializer,
    BrandVoiceSettingsSerializer,
)

def _token_response(user, status_code=status.HTTP_200_OK):
    refresh = RefreshToken.for_user(user)
    tokens = {'access': str(refresh.access_token), 'refresh': str(refresh)}
    return Response({'user': UserSerializer(user).data, **tokens, 'tokens': tokens}, status=status_code)


def _apply_browser_timezone(user, tz_name):
    """Store the browser's IANA timezone on the workspace (and its accounts) while it is still the UTC default,
    so best-time and schedule confirmations are shown in the user's local time."""
    from zoneinfo import ZoneInfo
    tz_name = (tz_name or '').strip()
    if not tz_name or tz_name == 'UTC':
        return
    try:
        ZoneInfo(tz_name)
    except Exception:  # noqa: BLE001 - ignore invalid names
        return
    org = resolve_user_organization(user)
    if not org or org.timezone not in ('', 'UTC'):
        return
    org.timezone = tz_name
    org.save(update_fields=['timezone'])
    from apps.social_accounts.models import SocialAccount
    SocialAccount.objects.filter(organization=org, timezone='UTC').update(timezone=tz_name)


class RegisterView(views.APIView):
    permission_classes = [permissions.AllowAny]
    # Public endpoint: ignore any Django-admin session cookie (it would force a CSRF check).
    authentication_classes = []
    throttle_scope = 'auth'

    def post(self, request):
        # Accounts are created by the workspace admin (Admin page / Django admin).
        if not getattr(settings, 'ALLOW_PUBLIC_SIGNUP', False):
            return Response({'detail': 'Sign-up is disabled. Ask your admin to create an account for you.'},
                            status=status.HTTP_403_FORBIDDEN)
        serializer = RegisterSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            _apply_browser_timezone(user, request.data.get('timezone'))
            return _token_response(user, status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


class LoginView(views.APIView):
    permission_classes = [permissions.AllowAny]
    # Public endpoint: ignore any Django-admin session cookie (it would force a CSRF check).
    authentication_classes = []
    throttle_scope = 'auth'

    def post(self, request):
        identifier = (request.data.get('email') or '').strip()
        password = request.data.get('password') or ''
        user = None
        if identifier and password:
            u = (
                User.objects.filter(email__iexact=identifier).order_by('id').first()
                or User.objects.filter(username__iexact=identifier).first()
            )
            if u:
                user = authenticate(username=u.username, password=password)
        if user and user.is_active:
            _apply_browser_timezone(user, request.data.get('timezone'))
            return _token_response(user)
        return Response({'detail': 'Invalid email or password.'}, status=status.HTTP_401_UNAUTHORIZED)


class ProfileView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        serializer = UserSerializer(request.user)
        return Response(serializer.data)

    def patch(self, request):
        user = request.user
        user_updated_fields = []

        name = request.data.get('name') or request.data.get('first_name')
        if name is not None:
            user.first_name = name.strip()
            user_updated_fields.append('first_name')

        if 'last_name' in request.data:
            user.last_name = (request.data.get('last_name') or '').strip()
            user_updated_fields.append('last_name')

        if 'email' in request.data:
            email = (request.data.get('email') or '').strip().lower()
            if email and email != user.email:
                try:
                    validate_email(email)
                    if User.objects.filter(email__iexact=email).exclude(id=user.id).exists():
                        return Response({'detail': 'Email is already in use by another account.'}, status=status.HTTP_400_BAD_REQUEST)
                    user.email = email
                    user_updated_fields.append('email')
                except ValidationError:
                    return Response({'detail': 'Invalid email address.'}, status=status.HTTP_400_BAD_REQUEST)

        current_password = request.data.get('current_password')
        new_password = request.data.get('new_password')
        if current_password or new_password:
            if not current_password or not new_password:
                return Response({'detail': 'Both current password and new password are required.'}, status=status.HTTP_400_BAD_REQUEST)
            if not user.check_password(current_password):
                return Response({'detail': 'Current password is incorrect.'}, status=status.HTTP_400_BAD_REQUEST)
            try:
                validate_password(new_password, user)
            except ValidationError as exc:
                return Response({'detail': ' '.join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
            user.set_password(new_password)
            user_updated_fields.append('password')

        if user_updated_fields:
            user.save()

        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile_updated_fields = []
        if 'avatar_url' in request.data:
            raw_avatar = (request.data.get('avatar_url') or '').strip()
            if raw_avatar:
                try:
                    raw_avatar = validate_public_http_url(raw_avatar, allow_relative=True)
                except ValueError as exc:
                    return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            profile.avatar_url = raw_avatar
            profile_updated_fields.append('avatar_url')
        if 'role' in request.data:
            profile.role = (request.data.get('role') or '').strip()
            profile_updated_fields.append('role')
        if profile_updated_fields:
            profile.save(update_fields=profile_updated_fields)

        return Response(UserSerializer(user).data)

class LogoutView(views.APIView):
    permission_classes = [permissions.AllowAny]
    # Public endpoint: ignore any Django-admin session cookie (it would force a CSRF check).
    authentication_classes = []

    def post(self, request):
        try:
            refresh_token = request.data.get('refresh')
            if refresh_token:
                try:
                    token = RefreshToken(refresh_token)
                    token.blacklist()
                except Exception:
                    pass
            return Response({'detail': 'Successfully logged out.'}, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({'detail': str(e)}, status=status.HTTP_200_OK)


def _is_org_owner(request, org):
    return TeamMember.objects.filter(organization=org, user=request.user, role='owner').exists()


def _owner_required(request, org):
    if not _is_org_owner(request, org):
        return Response({'detail': 'Only workspace owners can manage the team.'}, status=status.HTTP_403_FORBIDDEN)
    return None


def _frontend_url(request):
    """Base URL for links in emails.

    Never trust the request's Origin header on its own: an attacker could send a reset
    request with ``Origin: https://evil.example`` and receive the victim's reset token.
    Only origins this deployment already trusts are used.
    """
    base = (getattr(settings, 'FRONTEND_URL', '') or '').rstrip('/')
    if base:
        return base
    origin = (request.headers.get('Origin') or '').rstrip('/')
    trusted = set(getattr(settings, 'CSRF_TRUSTED_ORIGINS', []) or []) | set(getattr(settings, 'CORS_ALLOWED_ORIGINS', []) or [])
    if origin and origin in {o.rstrip('/') for o in trusted}:
        return origin
    # request.get_host() is validated against ALLOWED_HOSTS.
    try:
        return f"{request.scheme}://{request.get_host()}".rstrip('/')
    except Exception:  # noqa: BLE001 - DisallowedHost etc.
        return 'http://localhost:5173'


def _revoke_refresh_tokens(user):
    """Blacklist every refresh token issued to ``user`` (logout everywhere)."""
    try:
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
    except Exception:  # noqa: BLE001 - blacklist app not installed
        return
    for tok in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=tok)


def send_set_password_email(request, user, invited_by=None, org=None):
    """Email a one-time link to set/reset the password. Returns the link (shown only in DEBUG)."""
    from django.contrib.auth.tokens import default_token_generator
    from django.core.mail import send_mail
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = f"{_frontend_url(request)}/reset-password?uid={uid}&token={token}"
    if invited_by:
        subject = f"You're invited to {org.name if org else 'SocialSync'} on SocialSync"
        body = (f"Hi {user.first_name or ''},\n\n{invited_by.get_full_name() or invited_by.email} added you to "
                f"{org.name if org else 'their workspace'} on SocialSync.\n\nSet your password here (link valid for 3 days):\n{link}\n")
    else:
        subject = 'Reset your SocialSync password'
        body = (f"Hi {user.first_name or ''},\n\nUse this link to choose a new password (valid for 3 days):\n{link}\n\n"
                "If you did not ask for this, you can ignore this email.\n")
    try:
        send_mail(subject, body, None, [user.email], fail_silently=False)
    except Exception as exc:  # noqa: BLE001 - never leak SMTP errors to the client
        import logging
        logging.getLogger(__name__).error('Could not send email to %s: %s', user.email, exc)
    return link


class PasswordResetRequestView(views.APIView):
    """POST {email} -> emails a reset link. Always answers the same way so emails cannot be probed."""
    permission_classes = [permissions.AllowAny]
    # Public endpoint: ignore any Django-admin session cookie (it would force a CSRF check).
    authentication_classes = []
    throttle_scope = 'auth'

    def post(self, request):
        email = (request.data.get('email') or '').strip()
        payload = {'detail': 'If an account exists for that email, a reset link has been sent.'}
        user = User.objects.filter(email__iexact=email, is_active=True).first() if email else None
        if user:
            link = send_set_password_email(request, user)
            if settings.DEBUG and 'console' in settings.EMAIL_BACKEND:
                payload['dev_reset_url'] = link
        return Response(payload)


class PasswordResetConfirmView(views.APIView):
    """POST {uid, token, new_password} -> sets the password."""
    permission_classes = [permissions.AllowAny]
    # Public endpoint: ignore any Django-admin session cookie (it would force a CSRF check).
    authentication_classes = []
    throttle_scope = 'auth'

    def post(self, request):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_str
        from django.utils.http import urlsafe_base64_decode
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(request.data.get('uid') or '')))
        except Exception:  # noqa: BLE001
            user = None
        # A deactivated user must not be able to switch themselves back on with an old link.
        if (not user or not user.is_active
                or not default_token_generator.check_token(user, request.data.get('token') or '')):
            return Response({'detail': 'This link is invalid or has expired. Request a new one.'},
                            status=status.HTTP_400_BAD_REQUEST)
        new_password = request.data.get('new_password') or ''
        try:
            validate_password(new_password, user)
        except ValidationError as exc:
            return Response({'detail': ' '.join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        user.set_password(new_password)
        user.save(update_fields=['password'])
        _revoke_refresh_tokens(user)
        return Response({'detail': 'Password updated. You can sign in now.', 'email': user.email})


def _resolve_organization(request):
    """Return the authenticated user's organization strictly scoped to their tenant."""
    return resolve_user_organization(getattr(request, 'user', None))


def _get_or_create_invited_user(email, name, role_label, org=None):
    """Look up an existing user by email or create an active member record with an unusable password."""
    existing = User.objects.filter(email__iexact=email).first()
    if existing:
        if name and not existing.first_name:
            existing.first_name = name
            existing.save(update_fields=['first_name'])
        profile, _ = UserProfile.objects.get_or_create(
            user=existing,
            defaults={'role': role_label, 'organization': org},
        )
        if org and not profile.organization_id:
            profile.organization = org
            profile.save(update_fields=['organization'])
        return existing

    base_username = (email.split('@')[0] or 'member').strip()[:100]
    username = base_username
    counter = 1
    while User.objects.filter(username=username).exists():
        username = f"{base_username}{counter}"
        counter += 1

    user = User(
        username=username,
        email=email,
        first_name=name or base_username,
        is_active=True,
    )
    user.set_unusable_password()
    user.save()
    UserProfile.objects.get_or_create(user=user, defaults={'role': role_label, 'organization': org})
    return user


class TeamMemberListView(views.APIView):
    """List, invite/update, and remove PostgreSQL-backed Organization team members."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        org = _resolve_organization(request)
        members = (
            TeamMember.objects.filter(organization=org)
            .select_related('user')
            .order_by('-joined_at')
        )
        if not is_workspace_admin(request.user):
            members = members.none()  # only admins see who is in the team
        return Response({
            'organization': OrganizationSerializer(org).data,
            'members': TeamMemberSerializer(members, many=True).data,
            'meta_app_id': getattr(settings, 'META_APP_ID', ''),
        })

    def patch(self, request):
        org = _resolve_organization(request)
        if ('organization_name' in request.data or 'brand_voice' in request.data) and not _is_org_owner(request, org):
            return Response({'detail': 'Only workspace owners can change workspace settings.'},
                            status=status.HTTP_403_FORBIDDEN)
        updated_fields = []

        if 'organization_name' in request.data:
            org_name = (request.data.get('organization_name') or '').strip()
            if org_name:
                org.name = org_name
                updated_fields.append('name')

        if 'brand_voice' in request.data:
            org.brand_voice = (request.data.get('brand_voice') or '').strip()
            updated_fields.append('brand_voice')

        if updated_fields:
            org.save(update_fields=updated_fields + ['updated_at'])
            if 'brand_voice' in updated_fields:
                bvs, _ = BrandVoiceSettings.objects.get_or_create(organization=org)
                bvs.brand_prompt = org.brand_voice
                bvs.save(update_fields=['brand_prompt', 'updated_at'])

        profile_name = (request.data.get('profile_name') or '').strip()
        if profile_name:
            target_user = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None
            if not target_user:
                owner_member = TeamMember.objects.filter(organization=org, role='owner').select_related('user').first()
                target_user = owner_member.user if owner_member else None
            if target_user:
                target_user.first_name = profile_name
                target_user.save(update_fields=['first_name'])

        return Response({
            'organization': OrganizationSerializer(org).data,
            'profile_name': profile_name,
        })

    def post(self, request):
        email = (request.data.get('email') or '').strip().lower()
        name = (request.data.get('name') or '').strip()
        role = (request.data.get('role') or 'editor').strip().lower()

        if not email:
            return Response({'detail': 'Email address is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_email(email)
        except ValidationError:
            return Response({'detail': 'Please enter a valid email address.'}, status=status.HTTP_400_BAD_REQUEST)

        valid_roles = dict(TeamMember.ROLE_CHOICES)
        if role not in valid_roles:
            return Response(
                {'detail': f"Invalid role '{role}'. Choose owner, editor, or analyst."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        org = _resolve_organization(request)
        denied = _owner_required(request, org)
        if denied:
            return denied
        existing = User.objects.filter(email__iexact=email).first()
        if existing and TeamMember.objects.filter(user=existing).exclude(organization=org).exists():
            return Response({'detail': 'This person already belongs to another SocialSync workspace.'},
                            status=status.HTTP_400_BAD_REQUEST)
        invited_user = _get_or_create_invited_user(email, name, valid_roles[role], org=org)
        member, created = TeamMember.objects.update_or_create(
            organization=org,
            user=invited_user,
            defaults={'role': role},
        )
        invite_link = ''
        if not invited_user.has_usable_password():
            invite_link = send_set_password_email(request, invited_user, invited_by=request.user, org=org)
        payload = {'member': TeamMemberSerializer(member).data, 'created': created, 'invite_sent': bool(invite_link)}
        if invite_link and settings.DEBUG and 'console' in settings.EMAIL_BACKEND:
            payload['dev_invite_url'] = invite_link
        return Response(
            payload,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def delete(self, request):
        member_id = request.query_params.get('id') or request.data.get('id')
        if not member_id:
            return Response({'detail': 'Member id is required.'}, status=status.HTTP_400_BAD_REQUEST)

        org = _resolve_organization(request)
        denied = _owner_required(request, org)
        if denied:
            return denied
        member = TeamMember.objects.filter(id=member_id, organization=org).first()
        if not member:
            return Response({'detail': 'Team member not found.'}, status=status.HTTP_404_NOT_FOUND)

        if member.role == 'owner' and TeamMember.objects.filter(organization=org, role='owner').count() <= 1:
            return Response(
                {'detail': 'Cannot remove the last owner from the organization.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        removed_user = member.user
        member.delete()
        # Detach the user's profile from this workspace and sign them out everywhere;
        # otherwise resolve_user_organization() would re-attach them on their next request.
        UserProfile.objects.filter(user=removed_user, organization=org).update(organization=None)
        _revoke_refresh_tokens(removed_user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class WorkspaceSafetyView(views.APIView):
    """GET/PATCH /api/auth/safety/ - Global Pause Kill Switch, Approval Gate, Daily Cap & Quiet Hours."""
    permission_classes = [permissions.IsAuthenticated]

    def _payload(self, org, user):
        from apps.content.models import Post
        raw_max = getattr(org, 'max_posts_per_day', None)
        raw_qstart = getattr(org, 'quiet_hours_start', None)
        raw_qend = getattr(org, 'quiet_hours_end', None)
        return {
            'publishing_paused': bool(getattr(org, 'publishing_paused', False)),
            'require_post_approval': bool(getattr(org, 'require_post_approval', False)),
            'max_posts_per_day': int(raw_max) if raw_max is not None else 2,
            'quiet_hours_start': int(raw_qstart) if raw_qstart is not None else 23,
            'quiet_hours_end': int(raw_qend) if raw_qend is not None else 7,
            'pending_approvals_count': Post.objects.filter(organization=org, status='pending_approval').count(),
            'can_edit': is_workspace_admin(user),
        }

    def get(self, request):
        org = _resolve_organization(request)
        return Response(self._payload(org, request.user))

    def patch(self, request):
        if not is_workspace_admin(request.user):
            return Response({'error': 'Only a workspace admin can change safety settings.'},
                            status=status.HTTP_403_FORBIDDEN)
        org = _resolve_organization(request)
        d = request.data
        updated = []
        if 'publishing_paused' in d:
            org.publishing_paused = parse_bool(d.get('publishing_paused'), default=False)
            updated.append('publishing_paused')
        if 'require_post_approval' in d:
            org.require_post_approval = parse_bool(d.get('require_post_approval'), default=False)
            updated.append('require_post_approval')
        if 'max_posts_per_day' in d:
            try:
                org.max_posts_per_day = max(0, min(int(d.get('max_posts_per_day')), 20))
                updated.append('max_posts_per_day')
            except (TypeError, ValueError):
                pass
        if 'quiet_hours_start' in d:
            try:
                org.quiet_hours_start = max(0, min(int(d.get('quiet_hours_start')), 23))
                updated.append('quiet_hours_start')
            except (TypeError, ValueError):
                pass
        if 'quiet_hours_end' in d:
            try:
                org.quiet_hours_end = max(0, min(int(d.get('quiet_hours_end')), 23))
                updated.append('quiet_hours_end')
            except (TypeError, ValueError):
                pass
        if updated:
            org.save(update_fields=updated + ['updated_at'])
        return Response(self._payload(org, request.user))
