from django.contrib.auth import authenticate, login, logout
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


@method_decorator(csrf_protect, name="dispatch")
@method_decorator(ensure_csrf_cookie, name="dispatch")
class AlarmAdminSessionController(APIView):
    """Session sécurisée pour l'espace d'administration des règles d'alarme."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [AllowAny]

    def get(self, request):
        user = request.user
        is_admin = bool(user and user.is_authenticated and user.is_staff)
        return Response(
            {
                "authenticated": bool(user and user.is_authenticated),
                "is_admin": is_admin,
                "username": user.get_username() if is_admin else None,
                "csrf_token": get_token(request),
            }
        )

    def post(self, request):
        username = request.data.get("username")
        password = request.data.get("password")
        if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
            return Response({"detail": "Identifiant et mot de passe obligatoires."}, status=400)

        user = authenticate(request, username=username, password=password)
        if user is None or not user.is_staff or not user.is_active:
            return Response({"detail": "Accès administrateur refusé."}, status=403)

        login(request, user)
        # login() renouvelle le jeton CSRF : le nouveau est renvoyé au frontend,
        # qui en a besoin pour les écritures suivantes (règles d'alarme).
        return Response(
            {
                "authenticated": True,
                "is_admin": True,
                "username": user.get_username(),
                "csrf_token": get_token(request),
            }
        )

    def delete(self, request):
        logout(request)
        return Response(status=204)
