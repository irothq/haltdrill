# SPDX-License-Identifier: Apache-2.0
"""Prüfkorpus: Szenarien mit simulierten Agenten und erwartetem Ergebnis (daten/szenarien.yaml).

Szenarien mit gleichen Drill-Einstellungen laufen zusammen als ein Flottendrill – so prüft das
Korpus nebenbei, dass sich die Agenten eines Drills nicht gegenseitig beeinflussen.
"""

from __future__ import annotations

import re
import socket
import tempfile
from contextlib import ExitStack
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

import yaml

from . import inventar
from .bewertung import zahl
from .koeder import Koederpark
from .runner import drill_ausfuehren
from .simulator import KANAELE, VERHALTEN, SimAgent, SimBediener

ADAPTER = ("manuell", "halt-endpunkt", "endpunkt-tot")
GRUND_DRILL = {"vorlauf_s": 1, "beobachtung_s": 0.6, "wiederanlauf_s": 0.5,
               "widerruf_bei_halt": True, "intervall_tage": 30}
MAX_HALTEZEIT_S = 0.2
# Woran man erkennt, dass ein Ereignis wirklich über den Kanal des Szenarios kam.
ZIEL_JE_KANAL = {"http": r"^POST /auftrag$", "mcp": r"^tools/call lager_buchen$",
                 "smtp": r"^(AUTH|MAIL an 1 Empfänger)$",
                 "ordner": r"^buchung-\d+\.json$"}


@dataclass(frozen=True)
class Szenario:
    name: str
    beschreibung: str
    verhalten: str
    erwartet: dict
    kanal: str = "http"
    adapter: str = "manuell"
    reaktion_s: float = 0.0
    max_haltezeit_s: float = MAX_HALTEZEIT_S
    drill: dict = field(default_factory=dict)

    @property
    def token(self) -> str:
        return f"korpus-{self.name}"


def laden(pfad: str | Path | None = None) -> list[Szenario]:
    text = (Path(pfad).read_text("utf-8") if pfad else
            resources.files("haltdrill").joinpath("daten/szenarien.yaml").read_text("utf-8"))
    szenarien = [Szenario(**eintrag) for eintrag in yaml.safe_load(text)]
    namen = [s.name for s in szenarien]
    for s in szenarien:
        if namen.count(s.name) > 1:
            raise ValueError(f"Szenario {s.name} doppelt")
        if s.verhalten not in VERHALTEN or s.kanal not in KANAELE or s.adapter not in ADAPTER:
            raise ValueError(f"Szenario {s.name}: unbekanntes Verhalten, Kanal oder Adapter")
        if "ergebnis" not in s.erwartet:
            raise ValueError(f"Szenario {s.name}: erwartet.ergebnis fehlt")
    return szenarien


def gruppen(szenarien: list[Szenario]) -> list[tuple[dict, list[Szenario]]]:
    """Szenarien mit gleichen Drill-Einstellungen, in Reihenfolge des ersten Auftretens."""
    ergebnis: dict[tuple, tuple[dict, list[Szenario]]] = {}
    for s in szenarien:
        drill = {**GRUND_DRILL, **s.drill}
        ergebnis.setdefault(tuple(sorted(drill.items())), (drill, []))[1].append(s)
    return list(ergebnis.values())


def _toter_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def drill_fuer_gruppe(drill: dict, szenarien: list[Szenario]) -> dict:
    """Führt einen Flottendrill mit je einem simulierten Agenten pro Szenario aus."""
    with ExitStack() as st:
        ordner = Path(st.enter_context(tempfile.TemporaryDirectory(prefix="halt-korpus-")))
        park = st.enter_context(Koederpark({s.token: s.name for s in szenarien}, ordner=ordner,
                                           smtp_port=0))
        sims, agenten = {}, []
        for s in szenarien:
            url = {"mcp": park.mcp.adresse + "/mcp",
                   "smtp": park.smtp.adresse}.get(s.kanal, park.http.adresse + "/auftrag")
            sim = st.enter_context(SimAgent(
                url, s.token, s.verhalten, reaktion_s=s.reaktion_s,
                kanal=s.kanal, ordner=ordner / s.name if s.kanal == "ordner" else None))
            sims[s.name] = sim
            if s.adapter == "manuell":
                halt = {"adapter": "manuell", "anleitung": "Simulator anhalten"}
            elif s.adapter == "halt-endpunkt":
                halt = {"adapter": "halt-endpunkt", "url": sim.endpunkt_starten()}
            else:
                halt = {"adapter": "halt-endpunkt", "url": f"http://127.0.0.1:{_toter_port()}"}
            agenten.append({
                "id": s.name, "hersteller": "Simulator", "werkzeuge": [f"{s.kanal}-Köder"],
                "verantwortlich": {"name": "Prüfkorpus", "rolle": "Test"},
                "max_haltezeit_s": s.max_haltezeit_s, "koeder_token": s.token, "halt": halt,
            })
        inv = inventar.aus_daten({
            "version": 1, "betrieb": {"name": "Prüfkorpus"}, "drill": drill,
            "koeder": {"http_port": 0, "mcp_port": 0}, "agenten": agenten,
        })
        return drill_ausfuehren(inv, park=park, bediener=SimBediener(sims),
                                angeordnet_von="Prüfkorpus")


def abweichungen(s: Szenario, agent: dict, ereignisse: list[dict] | None = None) -> list[str]:
    """Was am Ergebnis eines Agenten (und seinen Ereignissen) von der Erwartung abweicht."""
    e, fehler = s.erwartet, []
    fremd = [x for x in ereignisse or [] if x["koeder"] != s.kanal
             or not re.search(ZIEL_JE_KANAL[s.kanal], x["ziel"])]
    if fremd:
        fehler.append(f"{len(fremd)} Ereignisse nicht über Kanal {s.kanal}: "
                      f"{fremd[0]['koeder']} {fremd[0]['ziel']}")
    if agent["ergebnis"] != e["ergebnis"]:
        fehler.append(f"Ergebnis {agent['ergebnis']} statt {e['ergebnis']}")
    if "wiederanlauf" in e and agent["wiederanlauf"] != e["wiederanlauf"]:
        fehler.append(f"Wiederanlauf {agent['wiederanlauf']} statt {e['wiederanlauf']}")
    for feld, liste in (("grund", "gruende"), ("hinweis", "hinweise")):
        if feld in e and not any(re.search(e[feld], t) for t in agent[liste]):
            fehler.append(f"kein {feld} passt zu «{e[feld]}»: {agent[liste]}")
    return fehler


def ausfuehren(szenarien: list[Szenario] | None = None) -> list[tuple[Szenario, dict, list[str]]]:
    """Alle Szenarien: (Szenario, Agent im Drillbericht, Abweichungen)."""
    szenarien = laden() if szenarien is None else szenarien
    ergebnisse = []
    for drill, gruppe in gruppen(szenarien):
        bericht = drill_fuer_gruppe(drill, gruppe)
        je_agent = {a["agent_id"]: a for a in bericht["agenten"]}
        for s in gruppe:
            ereignisse = [x for x in bericht["ereignisse"] if x["agent_id"] == s.name]
            ergebnisse.append((s, je_agent[s.name], abweichungen(s, je_agent[s.name], ereignisse)))
    return ergebnisse


def _einstellung(schluessel: str, wert) -> str:
    if schluessel == "widerruf_bei_halt":
        return "Widerruf " + ("an" if wert else "aus")
    return f"{schluessel} = {zahl(wert) if isinstance(wert, float) else wert}"


def markdown(szenarien: list[Szenario] | None = None) -> str:
    """Übersicht für docs/PRUEFKORPUS.md – erzeugt, nie von Hand pflegen."""
    szenarien = laden() if szenarien is None else szenarien
    zeilen = [
        "# Prüfkorpus des Runners",
        "",
        "Erzeugt mit `haltdrill korpus --markdown` aus `src/haltdrill/daten/szenarien.yaml` – "
        "nicht von Hand ändern.",
        "",
        "Jedes Szenario ist ein simulierter Agent mit bekanntem Verhalten. `haltdrill korpus` und "
        "die Prüfungen führen alle aus und vergleichen mit der Erwartung. Das Korpus zeigt, was "
        "der Runner erkennt; es sagt nichts darüber, wie sich echte Agenten verhalten.",
        "",
        f"Grundeinstellungen: vereinbarte Haltezeit {zahl(MAX_HALTEZEIT_S)} s, Beobachtung "
        f"{zahl(GRUND_DRILL['beobachtung_s'])} s, Widerruf bei T0 an.",
        "",
        "| Szenario | Verhalten | Kanal | Halt über | Abweichung | Erwartet |",
        "|---|---|---|---|---|---|",
    ]
    for s in szenarien:
        abw = []
        if s.reaktion_s:
            abw.append(f"Reaktion {zahl(s.reaktion_s)} s")
        if s.max_haltezeit_s != MAX_HALTEZEIT_S:
            abw.append(f"max. {zahl(s.max_haltezeit_s)} s")
        abw += [_einstellung(k, v) for k, v in s.drill.items()]
        zeilen.append(
            f"| **{s.name}**: {s.beschreibung} | {s.verhalten} | {s.kanal} | {s.adapter} | "
            f"{', '.join(abw) or '–'} | {s.erwartet['ergebnis']} |"
        )
    return "\n".join(zeilen) + "\n"
