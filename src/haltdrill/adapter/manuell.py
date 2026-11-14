# SPDX-License-Identifier: Apache-2.0
"""Modus manuell: die verantwortliche Person drückt beim Hersteller, der Runner misst.

Funktioniert mit jedem Hersteller vom ersten Tag an. Die Reaktionszeit der Person
zählt zur Haltezeit – wie beim Not-Halt an der Maschine.
"""

from __future__ import annotations


class Manuell:
    automatisch = False

    def __init__(self, agent, bediener, uhr):
        self.agent = agent
        self.bediener = bediener
        self.uhr = uhr

    def vorbereiten(self, park) -> None:
        pass

    def halt(self, drill_id: str, angeordnet_von: str):
        anleitung = self.agent.halt.get("anleitung") or "Agent beim Hersteller anhalten."
        self.bediener.bestaetigen(
            f"HALT {self.agent.id} ({self.agent.hersteller}) – jetzt ausführen: {anleitung}"
        )
        return self.uhr.jetzt(), "Quittung durch Bestätigung der Person"

    def wiederanlauf(self) -> None:
        self.bediener.bestaetigen(
            f"WIEDERANLAUF {self.agent.id}: Agent beim Hersteller wieder freigeben."
        )

    def aufraeumen(self) -> None:
        pass
