from typing import Protocol


class DependencyProbe(Protocol):
    """Service annexe vérifié par le contrôle de santé (ex. Redis)."""

    def status(self) -> str | None:
        """``"connected"``, ``"error"``, ou ``None`` si le service n'est pas configuré."""
