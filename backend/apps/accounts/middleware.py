from .scoping import clear_scope


class AccountScopeResetMiddleware:
    """Make sure an account scope never leaks between requests on a thread."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        clear_scope()
        try:
            return self.get_response(request)
        finally:
            clear_scope()
