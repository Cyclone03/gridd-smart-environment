import redis


class RedisProbe:
    """Adaptateur du port ``DependencyProbe`` : ``PING`` Redis (porte le temps
    réel des WebSocket ; en panne, plus aucune mise à jour n'arrive)."""

    TIMEOUT_SECONDS = 2

    def __init__(self, url):
        self._url = url

    def status(self):
        if not self._url:
            return None
        try:
            client = redis.Redis.from_url(
                self._url, socket_timeout=self.TIMEOUT_SECONDS, socket_connect_timeout=self.TIMEOUT_SECONDS
            )
            try:
                client.ping()
            finally:
                client.close()
            return "connected"
        except Exception:
            return "error"
