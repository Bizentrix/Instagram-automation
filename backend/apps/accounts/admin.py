"""
Django admin: on the User page you can put the user in a workspace, choose
Admin/Member and tick which Instagram/Facebook accounts a member may use.
(The same can be done in the app under Admin.)
"""
from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import User

from apps.social_accounts.models import SocialAccount

from .models import Organization, TeamMember, UserProfile


class TeamMemberInlineForm(forms.ModelForm):
    class Meta:
        model = TeamMember
        fields = ('organization', 'role', 'assigned_accounts')
        labels = {
            'organization': 'Workspace',
            'role': 'Role',
            'assigned_accounts': 'Accounts this user can use',
        }
        help_texts = {
            'role': 'Owner = Admin (sees every account, connects channels, manages users). '
                    'Editor/Analyst = Member (sees only the accounts ticked below).',
            'assigned_accounts': 'Only used for members. Move the accounts this user may post to into '
                                 '"Chosen". They appear for the user right away; no Instagram/Facebook login needed.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields['assigned_accounts']
        field.queryset = SocialAccount._base_manager.exclude(status='disconnected').order_by(
            'organization__name', 'platform', 'username')
        field.label_from_instance = lambda a: (
            f"{'@' + a.username.lstrip('@') if a.platform == 'instagram' else (a.display_name or a.username)}"
            f" ({a.platform.title()}) — {a.organization.name}"
        )
        field.required = False

    def clean(self):
        data = super().clean()
        org = data.get('organization')
        accounts = data.get('assigned_accounts')
        if org and accounts:
            wrong = [a for a in accounts if a.organization_id != org.id]
            if wrong:
                raise forms.ValidationError(
                    'These accounts belong to a different workspace: '
                    + ', '.join(str(a) for a in wrong))
        return data


class TeamMemberInline(admin.StackedInline):
    model = TeamMember
    form = TeamMemberInlineForm
    fk_name = 'user'
    extra = 1
    max_num = 1
    can_delete = True
    filter_horizontal = ('assigned_accounts',)
    verbose_name = 'SocialSync workspace access'
    verbose_name_plural = 'SocialSync workspace access'

    def get_extra(self, request, obj=None, **kwargs):
        return 0 if obj and obj.memberships.exists() else 1


class UserAdmin(BaseUserAdmin):
    inlines = [TeamMemberInline]
    list_display = ('username', 'email', 'first_name', 'workspace', 'role', 'is_active', 'is_superuser')

    @admin.display(description='Workspace')
    def workspace(self, obj):
        m = obj.memberships.select_related('organization').first()
        return m.organization.name if m else '—'

    @admin.display(description='Role')
    def role(self, obj):
        m = obj.memberships.first()
        if not m:
            return '—'
        return 'Admin' if m.role == 'owner' else 'Member'

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        user = form.instance
        member = user.memberships.first()
        if member:
            # Keep the profile pointing at the same workspace; admins never need a list.
            UserProfile.objects.update_or_create(user=user, defaults={'organization': member.organization})
            if member.role == 'owner':
                member.assigned_accounts.clear()


admin.site.unregister(User)
admin.site.register(User, UserAdmin)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug')
    search_fields = ('name', 'slug')
