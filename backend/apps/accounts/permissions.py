from .models import BrandVoiceSettings, Organization, TeamMember, UserProfile


def resolve_user_organization(user):
    """
    Resolve the authenticated user's Organization cleanly without leaking
    another tenant's data. Creates a dedicated workspace if a valid user has
    none yet.
    """
    if not user or not user.is_authenticated:
        return None

    membership = (
        TeamMember.objects.filter(user=user)
        .select_related('organization')
        .first()
    )
    if membership:
        return membership.organization

    profile = UserProfile.objects.filter(user=user).select_related('organization').first()
    if profile and profile.organization:
        # Legacy users linked only via their profile: re-attach them, but never
        # hand out ownership of a workspace that already has an owner.
        has_owner = TeamMember.objects.filter(organization=profile.organization, role='owner').exists()
        TeamMember.objects.get_or_create(
            organization=profile.organization,
            user=user,
            defaults={'role': 'editor' if has_owner else 'owner'},
        )
        return profile.organization

    base_name = (user.first_name or user.username or 'My').strip()
    org_name = f"{base_name}'s Workspace"
    base_slug = f"{(user.username or 'workspace').lower().replace(' ', '-')[:40]}"
    slug = base_slug
    counter = 1
    while Organization.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{counter}"
        counter += 1

    org = Organization.objects.create(name=org_name, slug=slug)
    TeamMember.objects.create(organization=org, user=user, role='owner')
    UserProfile.objects.update_or_create(user=user, defaults={'organization': org})
    BrandVoiceSettings.objects.get_or_create(organization=org)
    return org


# --- Workspace admin vs. member access -------------------------------------

ADMIN_ROLES = ('owner', 'admin')


def get_membership(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return None
    return TeamMember.objects.filter(user=user).select_related('organization').first()


def is_workspace_admin(user, membership=None):
    """Superusers and workspace owners manage accounts and users."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser:
        return True
    membership = membership or get_membership(user)
    # A user without any membership gets their own workspace (as owner) on
    # first use, see resolve_user_organization().
    return membership is None or membership.role in ADMIN_ROLES


def member_account_ids(user):
    """
    None for admins (no restriction); otherwise the ids of the social
    accounts an admin assigned to this member.
    """
    membership = get_membership(user)
    if is_workspace_admin(user, membership):
        return None
    through = TeamMember.assigned_accounts.through
    return list(
        through.objects.filter(
            teammember_id=membership.pk,
            socialaccount__organization_id=membership.organization_id,
        ).values_list('socialaccount_id', flat=True)
    )


try:  # DRF permission class
    from rest_framework.permissions import BasePermission

    class IsWorkspaceAdmin(BasePermission):
        message = 'Only a workspace admin can do this. Ask your admin.'

        def has_permission(self, request, view):
            return is_workspace_admin(request.user)
except ImportError:  # pragma: no cover
    pass
