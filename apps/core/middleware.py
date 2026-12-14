from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import resolve_url


class HtmxLoginRedirectMiddleware:
    """Send the whole page to login when a session expires during an HTMX request.

    Without this, HTMX would follow the redirect and insert the login page into
    whichever fragment was being updated.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.htmx and response.status_code == 302:
            login_url = resolve_url(settings.LOGIN_URL)
            if response["Location"].split("?")[0] == login_url:
                redirect = HttpResponse(status=204)
                redirect["HX-Redirect"] = login_url
                return redirect
        return response
