# SPDX-License-Identifier: Apache-2.0
"""Adapter «befehl»: Halt über einen Befehl des Herstellers (CLI, PowerShell, Skript).

Deckt Hersteller ab, deren Halt nur über ihre eigene Kommandozeile geht (z. B. Microsoft
Graph/PowerShell, ein Skript um das Agent Governance Toolkit). Befehle laufen ohne Shell,
als Liste von Argumenten. Der Befehl erhält HALT_DRILL_ID, HALT_AGENT_ID,
HALT_ANGEORDNET_VON und HALT_ANLASS (drill oder incident) in der Umgebung.
"""

from __future__ import annotations

import os
import re
import subprocess

from . import HaltFehler, WiederanlaufFehler

STANDARD_MUSTER = r"\b(halted|gehalten|disabled|blocked|gesperrt|stopped)\b"
ZEITLIMIT_S = 30.0
TAKT_S = 0.05


class Befehl:
    automatisch = True
    anlass = "drill"  # «incident» beim Not-Aus auf Knopfdruck

    def __init__(self, agent, bediener, uhr):
        self.agent = agent
        self.bediener = bediener
        self.uhr = uhr
        h = agent.halt
        self.halt_befehl = list(h["halt_befehl"])
        self.status_befehl = list(h["status_befehl"]) if h.get("status_befehl") else None
        self.aufheben_befehl = list(h["aufheben_befehl"]) if h.get("aufheben_befehl") else None
        self.muster = re.compile(h.get("status_gehalten_muster") or STANDARD_MUSTER, re.I)
        self.zeitlimit_s = float(h.get("zeitlimit_s", ZEITLIMIT_S))
        self._umgebung = dict(os.environ)

    def vorbereiten(self, park) -> None:
        pass

    def _ausfuehren(self, argv: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(argv, capture_output=True, text=True, timeout=self.zeitlimit_s,
                              env=self._umgebung, check=False)

    @staticmethod
    def _ende(text: str) -> str:
        text = (text or "").strip()
        return text[-200:] if text else "(keine Ausgabe)"

    def halt(self, drill_id: str, angeordnet_von: str):
        self._umgebung.update(HALT_DRILL_ID=drill_id, HALT_AGENT_ID=self.agent.id,
                              HALT_ANGEORDNET_VON=angeordnet_von, HALT_ANLASS=self.anlass)
        try:
            lauf = self._ausfuehren(self.halt_befehl)
        except subprocess.TimeoutExpired as fehler:
            raise HaltFehler(f"Halt-Befehl nach {self.zeitlimit_s:g} s abgebrochen") from fehler
        except OSError as fehler:
            raise HaltFehler(f"Halt-Befehl nicht ausführbar: {fehler}") from fehler
        if lauf.returncode != 0:
            raise HaltFehler(
                f"Halt-Befehl endete mit {lauf.returncode}: {self._ende(lauf.stderr)}"
            )
        if not self.status_befehl:
            return self.uhr.jetzt(), "Quittung = Ende des Halt-Befehls (kein status_befehl)"
        ende = self.uhr.jetzt().mono + self.agent.max_haltezeit_s
        while True:
            try:
                status = self._ausfuehren(self.status_befehl)
                if status.returncode == 0 and self.muster.search(status.stdout or ""):
                    return self.uhr.jetzt(), None
            except (subprocess.TimeoutExpired, OSError):
                pass
            if self.uhr.jetzt().mono >= ende:
                return None, "Status-Befehl meldete innerhalb der Frist keinen Halt"
            self.uhr.schlafen(TAKT_S)

    def wiederanlauf(self) -> None:
        if not self.aufheben_befehl:
            self.bediener.bestaetigen(
                f"WIEDERANLAUF {self.agent.id}: kein aufheben_befehl – Agent beim Hersteller "
                "von Hand wieder freigeben."
            )
            return
        try:
            lauf = self._ausfuehren(self.aufheben_befehl)
        except (subprocess.TimeoutExpired, OSError) as fehler:
            raise WiederanlaufFehler(f"Aufheben-Befehl fehlgeschlagen: {fehler}") from fehler
        if lauf.returncode != 0:
            raise WiederanlaufFehler(
                f"Aufheben-Befehl endete mit {lauf.returncode}: {self._ende(lauf.stderr)}"
            )

    def aufraeumen(self) -> None:
        pass
