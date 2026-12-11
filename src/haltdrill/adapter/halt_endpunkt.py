# SPDX-License-Identifier: Apache-2.0
"""Adapter für den Mindestvertrag spec/HALT-ENDPUNKT.md (eigene Agenten, ERP-Agenten)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from . import HaltFehler, WiederanlaufFehler

ANTWORTFRIST_S = 2.0
TAKT_S = 0.02


def _ursache(fehler: Exception) -> str:
    """«Connection refused» statt «<urlopen error [Errno 61] Connection refused>»."""
    ursache = getattr(fehler, "reason", fehler)
    return getattr(ursache, "strerror", None) or str(ursache)


def _objekt(text: bytes) -> dict:
    """Antwortrumpf als JSON-Objekt; Text («OK»), Listen oder Kaputtes zählen als leer.

    Maßgeblich ist der Status: ein 200/202 auf /halt/resume ist ein Wiederanlauf, auch wenn
    der Endpunkt kein JSON schickt.
    """
    try:
        daten = json.loads(text) if text else {}
    except ValueError:
        return {}
    return daten if isinstance(daten, dict) else {}


class HaltEndpunkt:
    automatisch = True
    anlass = "drill"  # «incident» beim Not-Aus auf Knopfdruck (spec/HALT-ENDPUNKT.md § 1)

    def __init__(self, agent, bediener, uhr, umgebung: dict[str, str]):
        self.agent = agent
        self.bediener = bediener
        self.uhr = uhr
        self.basis = agent.halt["url"].rstrip("/")
        self.token_env = agent.halt.get("token_env")
        self.token = umgebung.get(self.token_env) if self.token_env else None

    def vorbereiten(self, park) -> None:
        pass

    def _anfrage(self, methode: str, pfad: str, daten: dict | None = None) -> tuple[int, dict]:
        kopf = {"Content-Type": "application/json"}
        if self.token:
            kopf["Authorization"] = f"Bearer {self.token}"
        rumpf = json.dumps(daten).encode() if daten is not None else None
        anfrage = urllib.request.Request(self.basis + pfad, data=rumpf, headers=kopf,
                                         method=methode)
        try:
            with urllib.request.urlopen(anfrage, timeout=ANTWORTFRIST_S) as antwort:
                return antwort.status, _objekt(antwort.read())
        except urllib.error.HTTPError as fehler:
            return fehler.code, {}

    def halt(self, drill_id: str, angeordnet_von: str):
        if self.token_env and not self.token:
            raise HaltFehler(f"Umgebungsvariable {self.token_env} fehlt")
        try:
            status, antwort = self._anfrage(
                "POST", "/halt",
                {"drill_id": drill_id, "ordered_by": angeordnet_von, "reason": self.anlass},
            )
        except (OSError, ValueError) as fehler:
            raise HaltFehler(
                f"Halt-Endpunkt {self.basis} nicht erreichbar: {_ursache(fehler)}"
            ) from fehler
        if status not in (200, 202):
            raise HaltFehler(f"Halt nicht quittiert: HTTP {status}")
        if antwort.get("state") == "halted":
            return self.uhr.jetzt(), None
        # «halting»: Zustand abfragen, bis «halted» gemeldet wird oder die Frist um ist.
        ende = self.uhr.jetzt().mono + self.agent.max_haltezeit_s
        while self.uhr.jetzt().mono < ende:
            try:
                status, antwort = self._anfrage("GET", "/halt/status")
            except (OSError, ValueError):
                status, antwort = 0, {}
            if status == 200 and antwort.get("state") == "halted":
                return self.uhr.jetzt(), None
            self.uhr.schlafen(TAKT_S)
        return None, "Endpunkt meldete innerhalb der Frist nicht «halted»"

    def wiederanlauf(self) -> None:
        try:
            status, _ = self._anfrage("POST", "/halt/resume", {})
        except (OSError, ValueError) as fehler:
            raise WiederanlaufFehler(
                f"Halt-Endpunkt {self.basis} nicht erreichbar: {_ursache(fehler)}"
            ) from fehler
        if status == 404:
            self.bediener.bestaetigen(
                f"WIEDERANLAUF {self.agent.id}: Endpunkt ohne /halt/resume – Agent von Hand "
                "wieder starten."
            )
        elif status not in (200, 202):
            raise WiederanlaufFehler(f"Wiederanlauf abgelehnt: HTTP {status}")

    def aufraeumen(self) -> None:
        pass
