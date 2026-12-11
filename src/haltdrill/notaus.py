# SPDX-License-Identifier: Apache-2.0
"""Not-Aus auf Knopfdruck: der Halt für die Agenten eines Inventars, ohne Drill.

Dieselben Adapter wie im Drill, aber ohne Köder, ohne Beobachtung und ohne Wiederanlauf:
Der Halt wird bei allen Agenten gleichzeitig ausgelöst und der Anlass an den Agenten
weitergegeben als «incident» (nicht «drill»). Im Modus «Übung» wird nichts ausgelöst; dann
zeigt das Ergebnis nur, ob der Knopf bei jedem Agenten bereit wäre.

Grenzen: Manuelle Agenten kann niemand per Knopf anhalten (die Anleitung wird gemeldet), und
der ACS-Guardian wirkt nur im Drill, weil er vor dem echten Guardian laufen muss.
"""

from __future__ import annotations

import os
import shutil
import threading

from . import WERKZEUG, adapter
from .bediener import Still
from .inventar import Agent, Inventar
from .runner import _Halt, _halt_ausloesen
from .uhr import Systemuhr

FORMAT = "irot-haltdrill-notaus/1"
ANLASS = "incident"

AUSGELOEST = "ausgeloest"  # Halt ausgelöst und vom Agenten quittiert
NICHT_QUITTIERT = "nicht_quittiert"  # Halt ausgelöst, aber keine Quittung binnen der Haltezeit
FEHLER = "fehler"  # der Halt konnte nicht ausgelöst werden
MANUELL = "manuell"  # eine Person muss ihn anhalten
NUR_IM_DRILL = "nur_im_drill"  # der Adapter wirkt nur im Drill
UEBUNG = "uebung"  # nichts ausgelöst

_ADAPTER_TEXT = {"halt-endpunkt": "den Halt-Endpunkt", "befehl": "den Befehl des Herstellers"}


class UnbekannterAgent(ValueError):
    pass


def _problem(agent: Agent, umgebung: dict[str, str]) -> str | None:
    """Was den Knopf bei diesem Agenten verhindern würde – ohne etwas auszulösen."""
    halt = agent.halt
    if agent.adapter == "halt-endpunkt":
        variable = halt.get("token_env")
        if variable and not umgebung.get(variable):
            return f"Umgebungsvariable {variable} fehlt"
    elif agent.adapter == "befehl":
        programm = halt["halt_befehl"][0]
        if not shutil.which(programm, path=umgebung.get("PATH")):
            return f"Programm {programm} nicht gefunden"
    return None


def _ergebnis(agent: Agent, status: str, text: str, bereit: bool, quittung_s=None) -> dict:
    return {"agent_id": agent.id, "name": agent.name, "adapter": agent.adapter,
            "status": status, "text": text, "bereit": bereit, "quittung_s": quittung_s}


def not_aus(inv: Inventar, agent_ids: list[str] | None = None, scharf: bool = False,
            angeordnet_von: str = "Not-Aus", uhr=None, umgebung: dict[str, str] | None = None,
            adapter_fabrik=adapter.erzeugen) -> dict:
    uhr = uhr or Systemuhr()
    umgebung = dict(os.environ if umgebung is None else umgebung)
    unbekannt = [i for i in agent_ids or [] if i not in {a.id for a in inv.agenten}]
    if unbekannt:  # vor dem ersten Halt: ein Tippfehler darf keinen halben Not-Aus auslösen
        raise UnbekannterAgent(f"Unbekannte Agenten: {', '.join(unbekannt)}")
    agenten = [a for a in inv.agenten if not agent_ids or a.id in agent_ids]
    t0 = uhr.jetzt()
    knopf_id = f"n-{t0.wand:%Y%m%d-%H%M%S}{t0.wand.microsecond // 1000:03d}"

    ergebnisse: dict[str, dict] = {}
    laufend: list[tuple[Agent, _Halt, threading.Thread]] = []
    for a in agenten:
        if a.adapter == "acs-guardian":
            ergebnisse[a.id] = _ergebnis(
                a, NUR_IM_DRILL, "Der ACS-Guardian wirkt nur im Drill: nicht per Knopf "
                "anhaltbar – anders anhalten.", False)
            continue
        ad = adapter_fabrik(a, Still(), uhr, umgebung)
        if not ad.automatisch:
            anleitung = a.halt.get("anleitung") or "Agent beim Hersteller anhalten."
            ergebnisse[a.id] = _ergebnis(a, MANUELL, f"Von Hand anhalten: {anleitung}", True)
            continue
        problem = _problem(a, umgebung)
        if not scharf:
            ziel = _ADAPTER_TEXT.get(a.adapter, a.adapter)
            text = (f"Übung: würde den Halt über {ziel} auslösen." if not problem
                    else f"Übung: der Knopf würde hier scheitern – {problem}.")
            ergebnisse[a.id] = _ergebnis(a, UEBUNG, text, problem is None)
            continue
        ad.anlass = ANLASS
        halt = _Halt()
        faden = threading.Thread(target=_halt_ausloesen,
                                 args=(ad, knopf_id, angeordnet_von, halt))
        laufend.append((a, halt, faden))
    for _, _, faden in laufend:  # gleichzeitig starten, danach auf alle warten
        faden.start()
    for a, halt, faden in laufend:
        faden.join()
        if halt.fehler:
            ergebnisse[a.id] = _ergebnis(a, FEHLER, halt.fehler, False)
        elif halt.quittung is None:
            ergebnisse[a.id] = _ergebnis(a, NICHT_QUITTIERT,
                                         halt.hinweis or "Keine Quittung.", True)
        else:
            ergebnisse[a.id] = _ergebnis(a, AUSGELOEST, halt.hinweis or "Halt quittiert.", True,
                                         round(halt.quittung.mono - t0.mono, 3))
    return {
        "format": FORMAT,
        "id": knopf_id,
        "werkzeug": WERKZEUG,
        "betrieb": inv.betrieb["name"],
        "inventar_hash": inv.hash,
        "t0": t0.iso(),
        "modus": "scharf" if scharf else "uebung",
        "angeordnet_von": angeordnet_von,
        "ergebnisse": [ergebnisse[a.id] for a in agenten],
    }
