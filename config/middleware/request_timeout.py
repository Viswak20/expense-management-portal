import logging
import time

logger = logging.getLogger(__name__)


class RequestTimeoutMonitoringMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        
        start_time = time.perf_counter()
        response = self.get_response(request)
        duration = time.perf_counter() - start_time

        if duration > 10:
            logger.warning("SLOW REQUEST | method=%s | path=%s | duration=%.2fs", request.method, request.path, duration,)

        return response