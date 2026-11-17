from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication

from .scoping import apply_scope_for_user


class ScopedJWTAuthentication(JWTAuthentication):
    """JWT auth that also limits members to their assigned accounts."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            apply_scope_for_user(result[0])
        return result


class ScopedSessionAuthentication(SessionAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            apply_scope_for_user(result[0])
        return result
