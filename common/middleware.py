import logging
import time
import uuid

request_logger = logging.getLogger("flowpay.request")


class RequestIDMiddleware:
    """
    Attaches a unique request_id to every request so it can be
    correlated across application logs and audit log entries.
    Accepts an upstream X-Request-ID (e.g. set by Nginx) when present.
    """

    HEADER = "HTTP_X_REQUEST_ID"

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = (
            request.META.get(self.HEADER) or uuid.uuid4().hex
        )

        start = time.monotonic()
        response = self.get_response(request)
        duration_ms = round((time.monotonic() - start) * 1000, 2)

        response["X-Request-ID"] = request.request_id

        request_logger.info(
            "request.completed",
            extra={
                "request_id": request.request_id,
                "method": request.method,
                "path": request.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "user_id": getattr(request.user, "pk", None)
                if hasattr(request, "user") and request.user.is_authenticated
                else None,
            },
        )

        return response