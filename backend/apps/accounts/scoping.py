"""
Per-request account scoping for workspace members.

Admins (workspace owners and superusers) see every account in the workspace.
Members (editors/analysts) see only the social accounts an admin assigned to
them. Rather than patching every view, the API authentication classes record
"this request may only see accounts X, Y" in a context variable, and the
default managers of all account-related models apply that filter.

Background work (scheduler thread, webhooks, management commands, Django
admin) never sets the scope, so it always sees everything.
"""
import contextvars
from contextlib import contextmanager

from django.db import models
from django.db.models import Q  # noqa: F401  (re-exported for model managers)

_scope = contextvars.ContextVar('socialsync_account_scope', default=None)


class AccountScope:
    __slots__ = ('user_id', 'account_ids')

    def __init__(self, user_id, account_ids):
        self.user_id = user_id
        self.account_ids = frozenset(account_ids)


def current_scope():
    return _scope.get()


def set_scope(user_id, account_ids):
    return _scope.set(AccountScope(user_id, account_ids))


def clear_scope():
    _scope.set(None)


@contextmanager
def unscoped():
    """Temporarily lift the member filter (e.g. for internal bookkeeping)."""
    token = _scope.set(None)
    try:
        yield
    finally:
        _scope.reset(token)


def apply_scope_for_user(user):
    """Set the scope for an authenticated API user (no-op for admins)."""
    clear_scope()
    if not user or not getattr(user, 'is_authenticated', False):
        return
    from .permissions import member_account_ids
    ids = member_account_ids(user)
    if ids is not None:
        set_scope(user.pk, ids)


class AccountScopedManager(models.Manager):
    """
    Default manager that filters rows for members. Subclasses implement
    ``scope_q(scope)``. Defined as subclasses (no __init__ args) so Django's
    related managers, which subclass the default manager, keep working.
    """

    def scope_q(self, scope):  # pragma: no cover - overridden
        raise NotImplementedError

    def get_queryset(self):
        qs = super().get_queryset()
        scope = _scope.get()
        if scope is None:
            return qs
        return qs.filter(self.scope_q(scope))


def _field_manager(field):
    """Manager class filtering ``<field>_id IN allowed``."""
    return type(
        f'ScopedBy_{field}_Manager',
        (AccountScopedManager,),
        {'scope_q': lambda self, scope: Q(**{f'{field}_id__in': scope.account_ids})},
    )


AccountFieldManager = _field_manager('account')
SocialAccountFieldManager = _field_manager('social_account')


class SocialAccountScopedManager(AccountScopedManager):
    def scope_q(self, scope):
        return Q(pk__in=scope.account_ids)


def m2m_all_allowed_q(model, m2m_name, scope, owner_field=None):
    """
    Rows whose M2M account list is non-empty and entirely within the allowed
    accounts (so a member never sees or edits a dispatch that also targets an
    account they were not given). Optionally also rows owned by the user.
    """
    through = getattr(model, m2m_name).through
    src = f'{model._meta.model_name}_id'
    allowed = through.objects.filter(socialaccount_id__in=scope.account_ids).values(src)
    blocked = through.objects.exclude(socialaccount_id__in=scope.account_ids).values(src)
    q = Q(pk__in=allowed) & ~Q(pk__in=blocked)
    if owner_field:
        q |= Q(**{f'{owner_field}_id': scope.user_id})
    return q
