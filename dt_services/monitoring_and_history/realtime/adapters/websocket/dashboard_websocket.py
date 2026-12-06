import asyncio
import logging

from channels.db import database_sync_to_async

from dt_services.monitoring_and_history.realtime.core.domain.realtime_groups import RealtimeGroups

from .broadcast_websocket import BroadcastWebSocket

logger = logging.getLogger(__name__)


class DashboardWebSocket(BroadcastWebSocket):
    """``/ws/dashboard/`` : source unique des données du tableau de bord.

    À l'ouverture (et à chaque reconnexion), le serveur envoie un instantané
    complet ``dashboard.snapshot`` (zones, dernières mesures, alertes), puis
    les changements au fil de l'eau. Le client peut redemander l'instantané
    avec ``{"action": "snapshot"}`` (bouton « Rafraîchir ») et vérifier la
    connexion avec ``{"action": "ping"}`` (réponse ``{"event": "pong"}``).
    """

    group_name = RealtimeGroups.DASHBOARD

    SNAPSHOT_TIMEOUT_SECONDS = 15.0
    # Un instantané calculé il y a moins de ce délai est réutilisé tel quel.
    SNAPSHOT_REUSE_SECONDS = 1.0

    # Partagés par toutes les connexions du processus (une seule boucle asyncio).
    _snapshot_task = None
    _snapshot_cache = None  # (boucle, instant, instantané)

    async def connect(self):
        await super().connect()
        if self.joined:
            await self.send_snapshot()

    async def receive_json(self, content, **kwargs):
        action = content.get("action") if isinstance(content, dict) else None
        if action == "snapshot":
            await self.send_snapshot()
        else:
            await super().receive_json(content, **kwargs)

    @staticmethod
    def build_snapshot():
        # Import tardif : la composition charge les adaptateurs Django (ORM).
        from dt_services.monitoring_and_history.realtime.composition import dashboard_snapshot_service

        return dashboard_snapshot_service().snapshot()

    async def send_snapshot(self):
        try:
            snapshot = await asyncio.wait_for(asyncio.shield(self._shared_snapshot()), self.SNAPSHOT_TIMEOUT_SECONDS)
        except asyncio.CancelledError:
            raise  # navigateur parti : la tâche partagée continue pour les autres
        except Exception:
            logger.exception("Impossible de construire l'instantané du tableau de bord.")
            await self.send_json(
                {"event": "dashboard.error", "detail": "Le serveur GRIDD ne peut pas lire les données pour le moment."}
            )
            return
        await self.send_json({"event": "dashboard.snapshot", "data": snapshot})

    @classmethod
    def _shared_snapshot(cls):
        """Un seul calcul d'instantané à la fois pour toutes les connexions.

        Avant, chaque connexion (et chaque reconnexion après un délai dépassé)
        lançait son propre calcul dans le thread unique réservé à l'ORM : les
        calculs s'empilaient, chacun attendait les précédents et dépassait à
        son tour le délai — l'écran ne recevait plus jamais d'instantané.
        """
        loop = asyncio.get_running_loop()
        cached = cls._snapshot_cache
        if cached is not None and cached[0] is loop and loop.time() - cached[1] < cls.SNAPSHOT_REUSE_SECONDS:
            future = loop.create_future()
            future.set_result(cached[2])
            return future
        if cls._snapshot_task is None or cls._snapshot_task.done() or cls._snapshot_task.get_loop() is not loop:
            task = loop.create_task(database_sync_to_async(cls.build_snapshot)())

            def remember(done):
                if not done.cancelled() and done.exception() is None:
                    cls._snapshot_cache = (loop, loop.time(), done.result())

            task.add_done_callback(remember)
            cls._snapshot_task = task
        return cls._snapshot_task
