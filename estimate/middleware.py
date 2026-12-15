from django.core.cache import cache
from django.http import HttpResponse


class LoginRateLimitMiddleware:
    max_attempts = 5
    window_seconds = 300

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/login/" and request.method == "POST":
            address = request.META.get("REMOTE_ADDR", "unknown")
            key = f"login-attempts:{address}"
            attempts = cache.get(key, 0)
            if attempts >= self.max_attempts:
                return HttpResponse("Zbyt wiele prób logowania. Spróbuj ponownie za kilka minut.", status=429)
            cache.set(key, attempts + 1, self.window_seconds)
        return self.get_response(request)
