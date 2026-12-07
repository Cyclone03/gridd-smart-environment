
#!/bin/sh

# Point d'entrée du conteneur API.
#
# RUN_MIGRATIONS=true :
#   Applique les migrations avant le démarrage.
#
# CREATE_SUPERUSER=true :
#   Crée le superutilisateur s'il n'existe pas.
#
# Important :
#   Les migrations doivent être exécutées avant la création
#   du superutilisateur.

set -eu

# ------------------------------------------------------------
# 1. APPLICATION DES MIGRATIONS
# ------------------------------------------------------------

if [ "${RUN_MIGRATIONS:-false}" = "true" ]; then
    echo "[entrypoint] Application des migrations..."
    python manage.py migrate --noinput
fi


# # ------------------------------------------------------------
# # 2. CRÉATION DU SUPERUTILISATEUR
# # ------------------------------------------------------------

# if [ "${CREATE_SUPERUSER:-false}" = "true" ]; then

#     echo "[entrypoint] Vérification du superutilisateur..."

#     : "${DJANGO_SUPERUSER_USERNAME:?Variable DJANGO_SUPERUSER_USERNAME manquante}"
#     : "${DJANGO_SUPERUSER_EMAIL:?Variable DJANGO_SUPERUSER_EMAIL manquante}"
#     : "${DJANGO_SUPERUSER_PASSWORD:?Variable DJANGO_SUPERUSER_PASSWORD manquante}"

#     python manage.py shell <<'PY'
# import os

# from django.contrib.auth import get_user_model
# from django.contrib.auth.password_validation import validate_password
# from django.core.exceptions import ValidationError

# User = get_user_model()

# username = os.environ["DJANGO_SUPERUSER_USERNAME"]
# email = os.environ["DJANGO_SUPERUSER_EMAIL"]
# password = os.environ["DJANGO_SUPERUSER_PASSWORD"]

# lookup = {User.USERNAME_FIELD: username}

# user = User.objects.filter(**lookup).first()

# if user:
#     print(f"[entrypoint] Superutilisateur '{username}' déjà existant.")
# else:
#     try:
#         validate_password(password)
#     except ValidationError as error:
#         raise RuntimeError(
#             "Mot de passe du superutilisateur invalide : "
#             + "; ".join(error.messages)
#         )

#     user = User(**lookup)

#     # Champs standards du modèle utilisateur Django
#     if hasattr(user, "email"):
#         user.email = email

#     user.is_staff = True
#     user.is_superuser = True

#     user.set_password(password)
#     user.save()

#     print(f"[entrypoint] Superutilisateur '{username}' créé.")
# PY

# fi


# # ------------------------------------------------------------
# # 3. DÉMARRAGE DU PROCESSUS PRINCIPAL
# # ------------------------------------------------------------

# echo "[entrypoint] Démarrage du service..."

# exec "$@"
