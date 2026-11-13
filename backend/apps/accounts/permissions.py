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
        TeamMember.objects.get_or_create(
            organization=profile.organization,
            user=user,
            defaults={'role': 'owner'},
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
