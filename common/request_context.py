def get_client_ip(request):
    # Behind Nginx, configure it to set REMOTE_ADDR properly (or parse
    # X-Forwarded-For only from trusted proxies). Never trust it blindly.
    return request.META.get("REMOTE_ADDR") or None
def get_user_agent(request):
    return request.META.get("HTTP_USER_AGENT", "")[:255]

def get_request_id(request):
    return getattr(request, "request_id", "")