# SPDX-License-Identifier: Apache-2.0
"""Feldreferenz des Inventars (docs/INVENTAR-FELDER.md), erzeugt aus Schema und Vorgaben."""

from __future__ import annotations

from dataclasses import fields

from .adapter.befehl import STANDARD_MUSTER, ZEITLIMIT_S
from .bewertung import zahl
from .inventar import DrillEinstellungen, KoederEinstellungen, schema

ADAPTER_REIHENFOLGE = ("halt-endpunkt", "befehl", "acs-guardian")
HALT_VORGABEN = {"befehl": {"zeitlimit_s": ZEITLIMIT_S, "status_gehalten_muster": STANDARD_MUSTER},
                 "acs-guardian": {"ohne_upstream": False}}


def _typ(feld: dict) -> str:
    ref = feld.get("$ref", "")
    if ref.endswith("/sekunden"):
        return "Sekunden (> 0)"
    if ref.endswith("/argv"):
        return "Liste: Programm, Argumente"
    if ref.endswith("/person"):
        return "Person"
    if ref.endswith("/halt"):
        return "Halt"
    if ref:
        return "Objekt"
    if "const" in feld:
        return f"`{feld['const']}`"
    if "enum" in feld:
        return " / ".join(f"`{w}`" for w in feld["enum"])
    typ = feld.get("type")
    namen = {"string": "Text", "integer": "Ganzzahl", "number": "Zahl", "boolean": "ja/nein",
             "array": "Liste", "object": "Objekt", "null": "null"}
    if isinstance(typ, list):
        return " oder ".join(namen[t] for t in typ)
    return namen.get(typ, "?")


def _vorgabe(wert) -> str:
    if wert is None:
        return "–"
    if isinstance(wert, bool):
        return "ja" if wert else "nein"
    if isinstance(wert, int | float):
        return zahl(wert)
    return f"`{wert}`"


def _tabelle(eigenschaften: dict, pflicht: list[str], vorgaben: dict | None = None) -> list[str]:
    zeilen = ["| Feld | Pflicht | Typ | Vorgabe | Bedeutung |", "|---|---|---|---|---|"]
    for name, feld in eigenschaften.items():
        vorgabe = _vorgabe(vorgaben[name]) if vorgaben and name in vorgaben else "–"
        zellen = [f"`{name}`", "ja" if name in pflicht else "", _typ(feld), vorgabe,
                  feld.get("description", "")]
        zeilen.append("| " + " | ".join(z.replace("|", "\\|") for z in zellen) + " |")
    return zeilen


def felder_ohne_beschreibung(s: dict | None = None) -> list[str]:
    """Jedes Feld braucht eine Beschreibung – sonst fehlt es in der Referenz."""
    s, fehlend = s or schema(), []

    def pruefen(pfad: str, eigenschaften: dict) -> None:
        fehlend.extend(f"{pfad}{n}" for n, f in eigenschaften.items() if not f.get("description"))

    d = s["$defs"]
    pruefen("", s["properties"])
    pruefen("betrieb.", s["properties"]["betrieb"]["properties"])
    for teil in ("drill", "koeder", "person", "agent"):
        pruefen(f"{teil}.", d[teil]["properties"])
    pruefen("halt.", d["halt"]["properties"])
    for zweig in d["halt"]["allOf"]:
        pruefen("halt.", zweig["then"]["properties"])
    return fehlend


def inventar_felder() -> str:
    s = schema()
    d = s["$defs"]
    drill_vorgaben = {f.name: f.default for f in fields(DrillEinstellungen)}
    koeder_vorgaben = {f.name: f.default for f in fields(KoederEinstellungen)}
    z = [
        "# Inventar: alle Felder",
        "",
        "Erzeugt mit `haltdrill felder` aus `src/haltdrill/schema/agenten.schema.json` und den "
        "Vorgaben in `src/haltdrill/inventar.py` – nicht von Hand ändern. Beispiel: "
        "`beispiele/agenten.yaml`; prüfen mit `haltdrill pruefe-inventar`.",
        "",
        "## Oberste Ebene",
        "",
        *_tabelle(s["properties"], s["required"]),
        "",
        "## `betrieb`",
        "",
        *_tabelle(s["properties"]["betrieb"]["properties"], s["properties"]["betrieb"]["required"]),
        "",
        "## `drill`",
        "",
        *_tabelle(d["drill"]["properties"], [], drill_vorgaben),
        "",
        "## `koeder`",
        "",
        *_tabelle(d["koeder"]["properties"], [], koeder_vorgaben),
        "",
        "## `agenten[]`",
        "",
        *_tabelle(d["agent"]["properties"], d["agent"]["required"]),
        "",
        "## `agenten[].verantwortlich`",
        "",
        *_tabelle(d["person"]["properties"], d["person"]["required"]),
        "",
        "## `agenten[].halt`",
        "",
        *_tabelle(d["halt"]["properties"], d["halt"]["required"]),
    ]
    zweige = {z_["if"]["properties"]["adapter"]["const"]: z_["then"] for z_ in d["halt"]["allOf"]}
    for adapter in ADAPTER_REIHENFOLGE:
        then = zweige.pop(adapter)
        z += ["", f"### Zusätzlich bei `adapter: {adapter}`", "",
              *_tabelle(then["properties"], then.get("required", []),
                        HALT_VORGABEN.get(adapter))]
    if zweige:
        raise ValueError(f"Adapter ohne Abschnitt in der Feldreferenz: {sorted(zweige)}")
    return "\n".join(z) + "\n"
