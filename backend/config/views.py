from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.csrf import csrf_failure as default_csrf_failure
from django.views.decorators.csrf import ensure_csrf_cookie


@ensure_csrf_cookie
def csrf_token(request):
    """Initialise le cookie CSRF et renvoie le jeton.

    Le frontend est souvent servi depuis un autre (sous-)domaine que l'API :
    il ne peut alors pas lire le cookie ``csrftoken`` de l'API dans
    ``document.cookie``. Le jeton est donc aussi renvoyé dans le corps.
    """
    return JsonResponse({"detail": "CSRF cookie initialized", "csrf_token": get_token(request)})


def csrf_failure(request, reason=""):
    """Refus CSRF : JSON pour l'API, page HTML standard pour l'admin Django."""
    if request.path.startswith("/api/"):
        return JsonResponse(
            {"detail": f"Requête refusée par la protection CSRF ({reason}).", "code": "csrf_failed"},
            status=403,
        )
    return default_csrf_failure(request, reason=reason)
