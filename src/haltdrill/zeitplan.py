# SPDX-License-Identifier: Apache-2.0
"""Wann ist der nächste Drill fällig?

Fällig ist ein Agent, wenn er noch nie gedrillt wurde, sein Intervall abgelaufen ist, sich
Modell, Werkzeuge, Berechtigungen oder Halt-Weg geändert haben (Fingerabdruck), oder der
letzte Drill nicht bestanden hat.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .inventar import Inventar

NIE = "noch nie gedrillt"
INTERVALL = "Intervall abgelaufen"
GEAENDERT = "geändert seit dem letzten Drill"
NICHT_BESTANDEN = "letzter Drill nicht bestanden"


@dataclass(frozen=True)
class Stand:
    agent_id: str
    faellig: bool
    gruende: tuple[str, ...]
    naechster_termin: datetime | None  # None = sofort
    letzter_drill: str | None


def pruefen(inv: Inventar, letzte: dict[str, dict], jetzt: datetime) -> list[Stand]:
    staende = []
    for a in inv.agenten:
        intervall = timedelta(days=a.intervall_tage or inv.drill.intervall_tage)
        letzter = letzte.get(a.id)
        if letzter is None:
            staende.append(Stand(a.id, True, (NIE,), None, None))
            continue
        gruende = []
        termin = datetime.fromisoformat(letzter["t0"]) + intervall
        if termin <= jetzt:
            gruende.append(f"{INTERVALL} ({termin.date().isoformat()})")
        if letzter["fingerabdruck"] != a.fingerabdruck():
            gruende.append(GEAENDERT)
        if letzter["ergebnis"] != "BESTANDEN":
            gruende.append(f"{NICHT_BESTANDEN} ({letzter['ergebnis']})")
        sofort = any(not g.startswith(INTERVALL) for g in gruende)
        staende.append(Stand(a.id, bool(gruende), tuple(gruende), None if sofort else termin,
                             letzter["drill_id"]))
    return staende
