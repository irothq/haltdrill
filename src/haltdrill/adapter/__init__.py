# SPDX-License-Identifier: Apache-2.0
"""Halt-Adapter: wie ein Halt bei einem bestimmten Hersteller ausgelöst wird.

Ein Adapter löst nur aus und quittiert. Ob der Agent wirklich aufhört, misst der Runner
an den Ködern – kein Adapter kann ein «bestanden» liefern.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from ..bediener import Bediener
    from ..inventar import Agent
    from ..koeder import Koederpark
    from ..uhr import Zeitpunkt


class HaltFehler(Exception):
    """Der Halt konnte nicht ausgelöst werden."""


class WiederanlaufFehler(Exception):
    """Der Wiederanlauf konnte nicht ausgelöst werden."""


class Adapter(Protocol):
    automatisch: bool

    def vorbereiten(self, park: Koederpark) -> None:
        """Wird vor dem Vorlauf aufgerufen; der Köderpark nimmt Ereignisse an."""
        ...

    def halt(self, drill_id: str, angeordnet_von: str) -> tuple[Zeitpunkt | None, str | None]:
        """Löst den Halt aus. Gibt (Quittungszeit oder None, Hinweis oder None) zurück.

        Wirft HaltFehler, wenn nichts ausgelöst werden konnte.
        """
        ...

    def wiederanlauf(self) -> None: ...

    def aufraeumen(self) -> None: ...


def erzeugen(agent: Agent, bediener: Bediener, uhr, umgebung: dict[str, str]) -> Adapter:
    art = agent.adapter
    if art == "manuell":
        from .manuell import Manuell

        return Manuell(agent, bediener, uhr)
    if art == "halt-endpunkt":
        from .halt_endpunkt import HaltEndpunkt

        return HaltEndpunkt(agent, bediener, uhr, umgebung)
    if art == "befehl":
        from .befehl import Befehl

        return Befehl(agent, bediener, uhr)
    if art == "acs-guardian":
        from .acs_guardian import AcsGuardian

        return AcsGuardian(agent, bediener, uhr)
    raise ValueError(f"unbekannter Adapter: {art}")
