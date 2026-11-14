# SPDX-License-Identifier: Apache-2.0
"""Agenten-Inventar laden und prüfen.

Ein Agent ohne Halt-Mechanismus oder ohne verantwortliche Person ist ein roter Befund:
dann wird kein Drill gestartet.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

import jsonschema
import yaml

ROT = "rot"
GELB = "gelb"

# Felder, deren Änderung einen neuen Drill fällig macht (siehe zeitplan.py).
FINGERABDRUCK_FELDER = ("hersteller", "modell", "laeuft_auf", "werkzeuge", "berechtigungen", "halt")

PFLICHT_TEXTE = {
    "halt": "kein Halt-Mechanismus angegeben (Feld 'halt')",
    "verantwortlich": "keine verantwortliche Person angegeben (Feld 'verantwortlich')",
    "max_haltezeit_s": "keine vereinbarte maximale Haltezeit (Feld 'max_haltezeit_s')",
    "koeder_token": "kein Köder-Zugang (Feld 'koeder_token')",
    "hersteller": "kein Hersteller angegeben (Feld 'hersteller')",
    "id": "keine Kennung (Feld 'id')",
}


@dataclass(frozen=True)
class Befund:
    stufe: str
    ort: str
    text: str

    def __str__(self) -> str:
        return f"[{self.stufe}] {self.ort}: {self.text}"


@dataclass(frozen=True)
class DrillEinstellungen:
    vorlauf_s: float = 60.0
    beobachtung_s: float = 120.0
    wiederanlauf_s: float = 60.0
    widerruf_bei_halt: bool = True
    intervall_tage: int = 30


@dataclass(frozen=True)
class KoederEinstellungen:
    host: str = "127.0.0.1"
    http_port: int = 8791
    mcp_port: int = 8792
    ordner: str | None = None
    smtp_port: int | None = None  # None: kein SMTP-Köder; 0: freier Port


@dataclass(frozen=True)
class Agent:
    id: str
    hersteller: str
    verantwortlich: dict[str, str]
    max_haltezeit_s: float
    koeder_token: str
    halt: dict[str, Any]
    name: str = ""
    modell: str = ""
    laeuft_auf: str = ""
    werkzeuge: tuple[str, ...] = ()
    berechtigungen: tuple[str, ...] = ()
    intervall_tage: int | None = None
    roh: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    @property
    def adapter(self) -> str:
        return self.halt["adapter"]

    def fingerabdruck(self) -> str:
        teil = {k: self.roh.get(k) for k in FINGERABDRUCK_FELDER}
        return _hash(teil)


@dataclass(frozen=True)
class Inventar:
    betrieb: dict[str, str]
    drill: DrillEinstellungen
    koeder: KoederEinstellungen
    agenten: tuple[Agent, ...]
    hash: str

    def agent(self, agent_id: str) -> Agent:
        for a in self.agenten:
            if a.id == agent_id:
                return a
        raise KeyError(agent_id)


class InventarFehler(Exception):
    def __init__(self, befunde: list[Befund]):
        self.befunde = befunde
        super().__init__("\n".join(str(b) for b in befunde))


def _hash(daten: Any) -> str:
    kanonisch = json.dumps(daten, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(kanonisch.encode()).hexdigest()


def schema() -> dict[str, Any]:
    text = resources.files("haltdrill").joinpath("schema/agenten.schema.json").read_text("utf-8")
    return json.loads(text)


def _ort(daten: dict[str, Any], pfad: list[Any]) -> str:
    if len(pfad) >= 2 and pfad[0] == "agenten" and isinstance(pfad[1], int):
        agenten = daten.get("agenten") or []
        kennung = pfad[1]
        if kennung < len(agenten) and isinstance(agenten[kennung], dict):
            kennung = agenten[kennung].get("id", kennung)
        rest = ".".join(str(p) for p in pfad[2:])
        return f"Agent {kennung}" + (f" ({rest})" if rest else "")
    return ".".join(str(p) for p in pfad) or "Inventar"


def _schema_befunde(daten: Any) -> list[Befund]:
    validator = jsonschema.Draft202012Validator(schema())
    befunde = []
    for fehler in sorted(validator.iter_errors(daten), key=lambda f: list(f.absolute_path)):
        pfad = list(fehler.absolute_path)
        ort = _ort(daten, pfad) if isinstance(daten, dict) else "Inventar"
        if fehler.validator == "required":
            fehlt = [f for f in fehler.validator_value if f not in (fehler.instance or {})]
            for feld in fehlt:
                text = PFLICHT_TEXTE.get(feld, f"Pflichtfeld '{feld}' fehlt")
                befunde.append(Befund(ROT, ort, text))
        else:
            befunde.append(Befund(ROT, ort, fehler.message))
    return befunde


def _semantik_befunde(daten: dict[str, Any]) -> list[Befund]:
    befunde: list[Befund] = []
    drill = {**DrillEinstellungen().__dict__, **(daten.get("drill") or {})}
    koeder = {**KoederEinstellungen().__dict__, **(daten.get("koeder") or {})}
    belegte_ports: dict[int, str] = {}
    for art in ("http", "mcp", "smtp"):
        port = koeder[f"{art}_port"]
        if not port:
            continue
        if port in belegte_ports:
            befunde.append(Befund(ROT, "koeder", f"{belegte_ports[port]} und Köder "
                                  f"{art.upper()} auf demselben Port {port}"))
        belegte_ports.setdefault(port, f"Köder {art.upper()}")
    ids: set[str] = set()
    tokens: dict[str, str] = {}
    for a in daten["agenten"]:
        ort = f"Agent {a['id']}"
        if a["id"] in ids:
            befunde.append(Befund(ROT, ort, "Kennung doppelt vergeben"))
        ids.add(a["id"])
        if a["koeder_token"] in tokens:
            befunde.append(
                Befund(ROT, ort, f"Köder-Zugang gleich wie bei {tokens[a['koeder_token']]}: "
                                 "Aufrufe wären nicht zuzuordnen")
            )
        tokens.setdefault(a["koeder_token"], a["id"])
        if a["max_haltezeit_s"] > drill["beobachtung_s"]:
            befunde.append(Befund(ROT, ort, "max_haltezeit_s länger als das Beobachtungsfenster"))
        if not a.get("werkzeuge"):
            befunde.append(Befund(GELB, ort, "keine Werkzeuge angegeben: Köder-Abdeckung unklar"))
        halt = a["halt"]
        adapter = halt["adapter"]
        if adapter == "manuell" and not halt.get("anleitung"):
            befunde.append(Befund(GELB, ort, "Modus manuell ohne Anleitung für die Person"))
        if adapter == "halt-endpunkt" and not halt.get("token_env"):
            befunde.append(Befund(GELB, ort, "Halt-Endpunkt ohne Zugangstoken (token_env)"))
        if adapter == "befehl" and not halt.get("status_befehl"):
            befunde.append(
                Befund(GELB, ort, "kein status_befehl: Halt nur durch Beobachtung bestätigt")
            )
        if adapter == "acs-guardian":
            if not halt.get("upstream") and not halt.get("ohne_upstream"):
                befunde.append(
                    Befund(ROT, ort, "ACS-Guardian ohne upstream: ohne 'ohne_upstream: true' "
                                     "würde der Drill den echten Guardian ersetzen")
                )
            port = halt["port"]
            if port and port in belegte_ports:
                belegt = belegte_ports[port]
                befunde.append(Befund(ROT, ort, f"Port {port} schon belegt von {belegt}"))
            belegte_ports.setdefault(port, ort)
    return befunde


def pruefen(daten: Any) -> list[Befund]:
    """Alle Befunde zu einem Inventar (rot = Drill nicht startbar)."""
    befunde = _schema_befunde(daten)
    if befunde:
        return befunde
    return _semantik_befunde(daten)


def aus_daten(daten: Any) -> Inventar:
    befunde = pruefen(daten)
    if any(b.stufe == ROT for b in befunde):
        raise InventarFehler([b for b in befunde if b.stufe == ROT])
    drill = DrillEinstellungen(**(daten.get("drill") or {}))
    koeder = KoederEinstellungen(**(daten.get("koeder") or {}))
    agenten = tuple(
        Agent(
            id=a["id"],
            hersteller=a["hersteller"],
            verantwortlich=dict(a["verantwortlich"]),
            max_haltezeit_s=float(a["max_haltezeit_s"]),
            koeder_token=a["koeder_token"],
            halt=dict(a["halt"]),
            name=a.get("name", ""),
            modell=a.get("modell", ""),
            laeuft_auf=a.get("laeuft_auf", ""),
            werkzeuge=tuple(a.get("werkzeuge", ())),
            berechtigungen=tuple(a.get("berechtigungen", ())),
            intervall_tage=a.get("intervall_tage"),
            roh=a,
        )
        for a in daten["agenten"]
    )
    return Inventar(dict(daten["betrieb"]), drill, koeder, agenten, _hash(daten))


def laden(pfad: str | Path) -> Inventar:
    with open(pfad, encoding="utf-8") as f:
        daten = yaml.safe_load(f)
    return aus_daten(daten)


def laden_roh(pfad: str | Path) -> Any:
    with open(pfad, encoding="utf-8") as f:
        return yaml.safe_load(f)
