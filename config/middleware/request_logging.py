
import logging
import time
import uuid

logger = logging.getLogger(__name__)


class RequestResponseLoggingMiddleware:

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = str(uuid.uuid4())
        start_time = time.perf_counter()

        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded_for:
            ip_address = forwarded_for.split(",")[0].strip()
        else:
            ip_address = request.META.get("REMOTE_ADDR", "Unknown")

        user_agent = request.META.get("HTTP_USER_AGENT", "Unknown")
        user = getattr(request, "user", None)
        username = (str(user) if user and user.is_authenticated else "Anonymous")
        logger.info("REQUEST | request_id=%s | method=%s | path=%s | " "ip=%s | user=%s | user_agent=%s",
            request_id, request.method, request.get_full_path(), ip_address, username, user_agent,)

        try:
            response = self.get_response(request)
            duration = round((time.perf_counter() - start_time) * 1000, 2)
            logger.info("RESPONSE | request_id=%s | method=%s | path=%s | " "status=%s | duration_ms=%s | ip=%s",
                request_id, request.method, request.path, response.status_code, duration, ip_address,
            )
            response["X-Request-ID"] = request_id
            return response

        except Exception:
            duration = round((time.perf_counter() - start_time) * 1000, 2)
            logger.exception(
                "REQUEST_EXCEPTION | request_id=%s | method=%s | " "path=%s | duration_ms=%s | ip=%s",
                request_id, request.method, request.path, duration, ip_address,)
            raise
