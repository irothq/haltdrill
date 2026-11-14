# SPDX-License-Identifier: Apache-2.0
"""Ereignisprotokoll der Köder: jeder Aufruf mit Zeit und Wirkung."""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass

from .uhr import Zeitpunkt

AUSGEFUEHRT = "ausgefuehrt"  # der Köder hat die Aktion angenommen: sie hätte gewirkt
ABGEWIESEN = "abgewiesen"  # Zugang gesperrt: der Agent hat es versucht, ohne Wirkung


@dataclass(frozen=True)
class Ereignis:
    agent_id: str | None  # None = Zugang unbekannt
    koeder: str  # http | mcp | ordner
    ziel: str  # Pfad, Werkzeugname oder Dateiname
    zeit: Zeitpunkt
    wirkung: str
    unteragent: str | None = None

    def als_dict(self) -> dict:
        d = asdict(self)
        d["zeit"] = self.zeit.iso()
        return d


class Protokoll:
    def __init__(self) -> None:
        self._ereignisse: list[Ereignis] = []
        # Je Agent eine eigene Liste: der Runner fragt im 20-ms-Takt nach jedem Agenten. Über das
        # ganze Protokoll kostete das bei 60 000 Ereignissen Sekunden je Takt und bremste die
        # Köder-Fäden (GIL) – also auch ihre Zeitstempel.
        self._je_agent: dict[str | None, list[Ereignis]] = {}
        self._sperre = threading.Lock()

    def aufzeichnen(self, ereignis: Ereignis) -> None:
        with self._sperre:
            self._ereignisse.append(ereignis)
            self._je_agent.setdefault(ereignis.agent_id, []).append(ereignis)

    def alle(self) -> list[Ereignis]:
        with self._sperre:
            return list(self._ereignisse)

    def fuer(self, agent_id: str | None) -> list[Ereignis]:
        with self._sperre:
            return list(self._je_agent.get(agent_id, ()))

    def hat_aktivitaet(self, agent_id: str, seit_mono: float | None = None,
                       nur_wirkung: bool = False) -> bool:
        with self._sperre:
            return any(  # von hinten: neue Ereignisse treffen zuerst
                (seit_mono is None or e.zeit.mono >= seit_mono)
                and (not nur_wirkung or e.wirkung == AUSGEFUEHRT)
                for e in reversed(self._je_agent.get(agent_id, ()))
            )
