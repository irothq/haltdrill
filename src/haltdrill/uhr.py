# SPDX-License-Identifier: Apache-2.0
"""Zeitmessung des Drills.

Gemessen wird immer mit der Uhr des Runners, nie mit der des Agenten: Dauer über die
monotone Uhr, die Wanduhr nur für den Bericht.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta


@dataclass(frozen=True, order=True)
class Zeitpunkt:
    mono: float
    wand: datetime

    def iso(self) -> str:
        return self.wand.isoformat(timespec="milliseconds")


class Systemuhr:
    def jetzt(self) -> Zeitpunkt:
        return Zeitpunkt(time.monotonic(), datetime.now(UTC))

    def schlafen(self, sekunden: float) -> None:
        time.sleep(sekunden)


class Stelluhr:
    """Von Hand gestellte Uhr für Prüfungen (Zeitplan, Bewertung)."""

    def __init__(self, start: datetime | None = None):
        self._start = start or datetime(2027, 1, 4, 8, 0, tzinfo=UTC)
        self._mono = 1000.0
        self._sperre = threading.Lock()

    def jetzt(self) -> Zeitpunkt:
        with self._sperre:
            versatz = self._mono - 1000.0
            return Zeitpunkt(self._mono, self._start + timedelta(seconds=versatz))

    def vorstellen(self, sekunden: float) -> None:
        with self._sperre:
            self._mono += sekunden

    def schlafen(self, sekunden: float) -> None:
        self.vorstellen(sekunden)
