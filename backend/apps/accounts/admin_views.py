"""
Workspace admin: create users, set/reset their passwords and choose which
Instagram/Facebook accounts each member may use.

Admins (role "owner") see every account; members (role "editor") only see
the accounts assigned here, and they never have to connect Meta themselves.
"""
import re

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.social_accounts.models import SocialAccount

from .security_utils import parse_bool
from .models import TeamMember, UserProfile
from .permissions import IsWorkspaceAdmin, resolve_user_organization

ROLE_TO_DB = {'admin': 'owner', 'member': 'editor'}
USERNAME_RE = re.compile(r'^[\w.@+-]{3,150}$')


def _role_label(db_role):
    return 'admin' if db_role in ('owner', 'admin') else 'member'


def _account_payload(acc):
    return {
        'id': acc.id,
        'platform': acc.platform,
        'username': acc.username,
        'display_name': acc.display_name,
        'profile_picture_url': acc.profile_picture_url,
        'status': acc.status,
    }


def _org_accounts(org):
    return (
        SocialAccount.objects.filter(organization=org)
        .exclude(status='disconnected')
        .order_by('platform', 'username', 'display_name')
    )


def _member_payload(member, request_user):
    u = member.user
    is_admin = member.role in ('owner', 'admin')
    return {
        'id': u.id,
        'name': (f'{u.first_name} {u.last_name}'.strip() or u.username),
        'username': u.username,
        'email': u.email,
        'role': _role_label(member.role),
        'is_active': u.is_active,
        'is_self': u.id == request_user.id,
        # Admins always see every account; the list only matters for members.
        # Only accounts that are still connected (a disconnected one comes back if it is reconnected).
        'account_ids': [] if is_admin else sorted(
            a.id for a in member.assigned_accounts.all() if a.status != 'disconnected'),
        'last_login': u.last_login,
        'joined_at': member.joined_at,
    }


def _admin_count(org, exclude_user_id=None):
    qs = TeamMember.objects.filter(organization=org, role__in=('owner', 'admin'), user__is_active=True)
    if exclude_user_id:
        qs = qs.exclude(user_id=exclude_user_id)
    return qs.count()


def _clean_account_ids(org, raw):
    if raw in (None, ''):
        return []
    if not isinstance(raw, (list, tuple)):
        raise ValueError('account_ids must be a list.')
    try:
        ids = {int(x) for x in raw}
    except (TypeError, ValueError):
        raise ValueError('account_ids must contain account ids.')
    valid = set(_org_accounts(org).filter(pk__in=ids).values_list('id', flat=True))
    if ids - valid:
        raise ValueError('One or more accounts are not connected to this workspace.')
    return sorted(valid)


def _validate_identity(data, existing_user=None):
    """Validate username/email/password; returns cleaned dict or error string."""
    out = {}
    if 'username' in data or existing_user is None:
        username = (data.get('username') or '').strip()
        if not USERNAME_RE.match(username):
            return None, 'Username must be 3+ characters (letters, numbers, . _ - @ +).'
        clash = User.objects.filter(username__iexact=username)
        if existing_user:
            clash = clash.exclude(pk=existing_user.pk)
        if clash.exists():
            return None, 'That username is already taken.'
        out['username'] = username
    if 'email' in data:
        email = (data.get('email') or '').strip().lower()
        if email:
            try:
                validate_email(email)
            except ValidationError:
                return None, 'Enter a valid email address.'
            clash = User.objects.filter(email__iexact=email)
            if existing_user:
                clash = clash.exclude(pk=existing_user.pk)
            if clash.exists():
                return None, 'That email is already used by another user.'
        out['email'] = email
    if 'name' in data:
        out['first_name'] = (data.get('name') or '').strip()[:150]
        out['last_name'] = ''
    password = data.get('password')
    if existing_user is None or password:
        if not password:
            return None, 'Set a password for the user.'
        try:
            validate_password(password, existing_user)
        except ValidationError as exc:
            return None, ' '.join(exc.messages)
        out['password'] = password
    return out, None


class AdminUserListView(views.APIView):
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def get(self, request):
        org = resolve_user_organization(request.user)
        members = (
            TeamMember.objects.filter(organization=org)
            .select_related('user')
            .prefetch_related('assigned_accounts')
            .order_by('-role', 'user__first_name', 'user__username')
        )
        return Response({
            'users': [_member_payload(m, request.user) for m in members],
            'accounts': [_account_payload(a) for a in _org_accounts(org)],
        })

    def post(self, request):
        org = resolve_user_organization(request.user)
        data = request.data
        role = ROLE_TO_DB.get(str(data.get('role') or 'member').lower())
        if not role:
            return Response({'detail': 'Role must be admin or member.'}, status=status.HTTP_400_BAD_REQUEST)
        cleaned, error = _validate_identity(data)
        if error:
            return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)
        try:
            account_ids = _clean_account_ids(org, data.get('account_ids'))
        except ValueError as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            password = cleaned.pop('password')
            user = User(**cleaned)
            user.set_password(password)
            user.save()
            UserProfile.objects.update_or_create(user=user, defaults={'organization': org})
            member = TeamMember.objects.create(organization=org, user=user, role=role)
            if role != 'owner':
                member.assigned_accounts.set(account_ids)
        return Response(_member_payload(member, request.user), status=status.HTTP_201_CREATED)


class AdminUserDetailView(views.APIView):
    permission_classes = [permissions.IsAuthenticated, IsWorkspaceAdmin]

    def _get_member(self, request, user_id):
        org = resolve_user_organization(request.user)
        member = (
            TeamMember.objects.filter(organization=org, user_id=user_id)
            .select_related('user').first()
        )
        return org, member

    def patch(self, request, user_id):
        org, member = self._get_member(request, user_id)
        if not member:
            return Response({'detail': 'User not found.'}, status=status.HTTP_404_NOT_FOUND)
        user = member.user
        data = request.data
        is_self = user.id == request.user.id

        new_role = member.role
        if 'role' in data:
            new_role = ROLE_TO_DB.get(str(data.get('role') or '').lower())
            if not new_role:
                return Response({'detail': 'Role must be admin or member.'}, status=status.HTTP_400_BAD_REQUEST)
        new_active = user.is_active
        if 'is_active' in data:
            new_active = parse_bool(data.get('is_active'), default=user.is_active)

        if member.role == 'owner' and (new_role != 'owner' or not new_active):
            if is_self:
                return Response({'detail': "You can't remove your own admin access."}, status=status.HTTP_400_BAD_REQUEST)
            if _admin_count(org, exclude_user_id=user.id) == 0:
                return Response({'detail': 'The workspace needs at least one admin.'}, status=status.HTTP_400_BAD_REQUEST)

        cleaned, error = _validate_identity(data, existing_user=user)
        if error:
            return Response({'detail': error}, status=status.HTTP_400_BAD_REQUEST)
        account_ids = None
        if 'account_ids' in data:
            try:
                account_ids = _clean_account_ids(org, data.get('account_ids'))
            except ValueError as exc:
                return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            password = cleaned.pop('password', None)
            for field, value in cleaned.items():
                setattr(user, field, value)
            if password:
                user.set_password(password)
            user.is_active = new_active
            user.save()
            if password or not new_active:
                # An admin password reset or deactivation must end existing sessions.
                from .views import _revoke_refresh_tokens
                _revoke_refresh_tokens(user)
            if new_role != member.role:
                member.role = new_role
                member.save(update_fields=['role'])
            if new_role == 'owner':
                member.assigned_accounts.clear()
            elif account_ids is not None:
                member.assigned_accounts.set(account_ids)
        member.refresh_from_db()
        return Response(_member_payload(member, request.user))

    def delete(self, request, user_id):
        org, member = self._get_member(request, user_id)
        if not member:
            return Response({'detail': 'User not found.'}, status=status.HTTP_404_NOT_FOUND)
        if member.user_id == request.user.id:
            return Response({'detail': "You can't remove yourself."}, status=status.HTTP_400_BAD_REQUEST)
        if member.role == 'owner' and _admin_count(org, exclude_user_id=member.user_id) == 0:
            return Response({'detail': 'The workspace needs at least one admin.'}, status=status.HTTP_400_BAD_REQUEST)
        user = member.user
        with transaction.atomic():
            member.delete()
            # Users created for this workspace only: remove the login as well.
            if not TeamMember.objects.filter(user=user).exists() and not user.is_superuser:
                user.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
