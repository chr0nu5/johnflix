"""CORS for the packaged, cookie-free viewer on TV web engines.

File origins are opaque and never establish identity. Allow only the viewer's
explicit bearer-token traffic, independently of the web site's origin list.
"""

import re

from django.http import HttpResponse
from django.utils.cache import patch_vary_headers

VIEWER = re.compile(
    r"/(?:home/feed|discovery/(?:libraries|network|collections|session|surprise)"
    r"|search|watchlist|favorites|browse/[\w.:-]+|screening/[\w-]+"
    r"|movies|(?:movies|episodes|media)/[\w-]+(?:/toggle-watchlist)?"
    r"|contents/[\w-]+/media/(?:all|continue-watching)"
    r"|media/[\w-]+/seasons(?:/\d+/episodes)?|cinema/(?:room|quality)"
    r"|user/playlists(?:/[\w-]+/(?:add|remove)-(?:movie|media))?)/"
)
AUTH = {"/auth/login/", "/auth/refresh/"}
HEADERS = {"x-johnflix-tv", "authorization", "content-type"}


def packaged_viewer(get_response):
    def middleware(request):
        headers = request.headers
        path = request.path_info
        origin = headers.get("Origin")
        auth = path in AUTH
        if (
            origin not in {"null", "file://", "file://localhost"}
            or headers.get("Cookie")
            or not (auth or VIEWER.fullmatch(path))
        ):
            return get_response(request)

        methods = {"POST"} if auth else {"GET", "POST"}
        if request.method == "OPTIONS":
            asked = {h.strip().lower() for h in headers.get("Access-Control-Request-Headers", "").split(",")}
            if (
                headers.get("Access-Control-Request-Method") not in methods
                or "x-johnflix-tv" not in asked
                or (not auth and "authorization" not in asked)
                or not asked <= HEADERS
            ):
                return get_response(request)
            response = HttpResponse(status=204)
            response["Access-Control-Allow-Headers"] = ", ".join(sorted(HEADERS))
            response["Access-Control-Allow-Methods"] = ", ".join(sorted(methods))
            response["Access-Control-Max-Age"] = "600"
            patch_vary_headers(response, ["Access-Control-Request-Headers", "Access-Control-Request-Method"])
        elif (
            request.method in methods
            and headers.get("X-Johnflix-TV") == "1"
            and (auth or headers.get("Authorization", "").startswith("Bearer "))
        ):
            response = get_response(request)
        else:
            return get_response(request)

        del response["Access-Control-Allow-Credentials"]
        response["Access-Control-Allow-Origin"] = origin
        patch_vary_headers(response, ["Origin", "X-Johnflix-TV"])
        return response

    return middleware
