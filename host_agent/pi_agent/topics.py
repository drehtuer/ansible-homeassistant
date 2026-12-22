"""The MQTT topics of the agent, in one place.

The layout is documented in README.adoc ("Host agent") and in the design
of the add-audio-player change; Home Assistant learns it from the
discovery payloads, so only this module has to know it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Topics:
    """Topics below one prefix, e.g. ``pi-agent/yogsothoth``."""

    prefix: str
    discovery_prefix: str = "homeassistant"

    @property
    def availability(self) -> str:
        """``online``/``offline``, retained; ``offline`` is the will."""
        return f"{self.prefix}/availability"

    @property
    def cmd_pairing(self) -> str:
        """Any (non-retained) message opens the pairing window."""
        return f"{self.prefix}/cmd/pairing"

    @property
    def state_pairing(self) -> str:
        return f"{self.prefix}/state/pairing"

    @property
    def state_bluetooth(self) -> str:
        return f"{self.prefix}/state/bluetooth"

    @property
    def state_audio(self) -> str:
        return f"{self.prefix}/state/audio"

    @property
    def state_health(self) -> str:
        return f"{self.prefix}/state/health"

    @property
    def state_errors(self) -> str:
        return f"{self.prefix}/state/errors"

    @property
    def ha_status(self) -> str:
        """Home Assistant's birth and will topic."""
        return f"{self.discovery_prefix}/status"

    def discovery(self, component: str, node_id: str, object_id: str) -> str:
        """Where Home Assistant expects one entity's discovery config."""
        return (
            f"{self.discovery_prefix}/{component}/{node_id}/{object_id}/config"
        )
