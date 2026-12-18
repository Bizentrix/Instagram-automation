from rest_framework import serializers
from django.contrib.auth.models import User
from .models import Organization, UserProfile, TeamMember, BrandVoiceSettings

class UserSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source='profile.role', read_only=True)
    avatar_url = serializers.CharField(source='profile.avatar_url', read_only=True)
    avatar = serializers.CharField(source='profile.avatar_url', read_only=True)
    organization_id = serializers.SerializerMethodField()
    name = serializers.SerializerMethodField()
    organization = serializers.SerializerMethodField()
    is_workspace_admin = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'name',
            'role',
            'avatar_url',
            'avatar',
            'organization_id',
            'organization',
            'is_workspace_admin',
        )

    def get_is_workspace_admin(self, obj):
        from .permissions import is_workspace_admin
        return is_workspace_admin(obj)

    def get_name(self, obj):
        full = f"{obj.first_name} {obj.last_name}".strip()
        return full or obj.username or obj.email

    def get_organization_id(self, obj):
        profile = getattr(obj, 'profile', None)
        if profile and profile.organization_id:
            return profile.organization_id
        membership = obj.memberships.first()
        return membership.organization_id if membership else None

    def get_organization(self, obj):
        profile = getattr(obj, 'profile', None)
        if profile and profile.organization_id:
            return profile.organization.name
        membership = obj.memberships.select_related('organization').first()
        return membership.organization.name if membership else ''


class BrandVoiceSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = BrandVoiceSettings
        fields = '__all__'

class OrganizationSerializer(serializers.ModelSerializer):
    hf_configured = serializers.SerializerMethodField()
    pexels_configured = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        exclude = ('hf_token', 'pexels_api_key')

    def get_hf_configured(self, obj):
        return bool(obj.get_hf_token())

    def get_pexels_configured(self, obj):
        return bool(obj.get_pexels_api_key())

class RegisterSerializer(serializers.Serializer):
    fullName = serializers.CharField(required=True)
    email = serializers.EmailField(required=True)
    password = serializers.CharField(write_only=True, required=True)
    orgName = serializers.CharField(required=False, allow_blank=True, default='My Agency')

    def validate_email(self, value):
        value = value.strip().lower()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('An account with this email already exists. Sign in instead.')
        return value

    def validate(self, attrs):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError
        candidate = User(username=attrs['email'].split('@')[0], email=attrs['email'], first_name=attrs.get('fullName', ''))
        try:
            validate_password(attrs['password'], candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': list(exc.messages)})
        attrs['orgName'] = (attrs.get('orgName') or '').strip() or 'My Workspace'
        return attrs

    def create(self, validated_data):
        email = validated_data['email']
        username = email.split('@')[0]
        # Ensure unique username
        base_username = username
        counter = 1
        while User.objects.filter(username=username).exists():
            username = f"{base_username}{counter}"
            counter += 1

        user = User.objects.create_user(
            username=username,
            email=email,
            password=validated_data['password'],
            first_name=validated_data.get('fullName', '')
        )

        from django.utils.text import slugify
        org_slug = slugify(validated_data['orgName']) or 'workspace'
        base_slug = org_slug
        c = 1
        while Organization.objects.filter(slug=org_slug).exists():
            org_slug = f"{base_slug}-{c}"
            c += 1

        org = Organization.objects.create(
            name=validated_data.get('orgName', 'My Agency'),
            slug=org_slug
        )

        UserProfile.objects.create(
            user=user,
            organization=org,
            role='Agency Admin'
        )

        TeamMember.objects.create(
            organization=org,
            user=user,
            role='owner'
        )

        BrandVoiceSettings.objects.get_or_create(
            organization=org,
            defaults={'brand_prompt': org.brand_voice or ''},
        )

        return user


class TeamMemberSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    email = serializers.EmailField(source='user.email', read_only=True)
    username = serializers.CharField(source='user.username', read_only=True)
    role_label = serializers.CharField(source='get_role_display', read_only=True)

    class Meta:
        model = TeamMember
        fields = ('id', 'name', 'email', 'username', 'role', 'role_label', 'joined_at')

    def get_name(self, obj):
        full = f"{obj.user.first_name} {obj.user.last_name}".strip()
        return full or obj.user.username or obj.user.email
