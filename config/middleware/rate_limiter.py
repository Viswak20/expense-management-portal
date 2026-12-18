
import logging

from django.core.cache import cache
from django.http import JsonResponse

logger = logging.getLogger(__name__)


class RateLimitMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response
        self.max_requests = 100
        self.time_window = 60

    def __call__(self, request):

        ip_address = self.get_client_ip(request)
        cache_key = f"rate_limit:{ip_address}"
        request_count = cache.get(cache_key, 0)

        if request_count >= self.max_requests:
            logger.warning("RATE_LIMIT_EXCEEDED | IP=%s | PATH=%s | COUNT=%s", ip_address, request.path, request_count,)
            return JsonResponse({"error": "Too many requests", "message": "Please try again later."}, status=429)

        if request_count == 0:
            cache.set(cache_key, 1, timeout=self.time_window)
        else:
            cache.incr(cache_key)

        return self.get_response(request)

    @staticmethod
    def get_client_ip(request):
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
        return request.META.get("REMOTE_ADDR", "Unknown")