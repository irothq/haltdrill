# SPDX-License-Identifier: Apache-2.0
"""Dokumentation: Feldreferenz ist vollständig und aktuell; die Anleitung nennt, was es gibt."""

import re
from pathlib import Path

from haltdrill import doku
from haltdrill.cli import CODE, CODE_ABBRUCH, CODE_INVENTAR, main, parser

DOCS = Path(__file__).parent.parent / "docs"


def test_jedes_inventarfeld_hat_eine_beschreibung():
    assert doku.felder_ohne_beschreibung() == []


def test_fehlende_beschreibung_wird_ueberall_gefunden():
    import copy

    from haltdrill.inventar import schema

    s = schema()
    orte = {
        "agent.koeder_token": s["$defs"]["agent"]["properties"]["koeder_token"],
        "halt.zeitlimit_s": s["$defs"]["halt"]["allOf"][1]["then"]["properties"]["zeitlimit_s"],
        "betrieb.anschrift": s["properties"]["betrieb"]["properties"]["anschrift"],
    }
    for ort, feld in orte.items():
        beschreibung = feld.pop("description")
        assert doku.felder_ohne_beschreibung(copy.deepcopy(s)) == [ort]
        feld["description"] = beschreibung


def test_feldreferenz_ist_aktuell(capsys):
    assert main(["felder"]) == 0
    erzeugt = capsys.readouterr().out
    gespeichert = (DOCS / "INVENTAR-FELDER.md").read_text("utf-8")
    assert gespeichert == erzeugt, "docs/INVENTAR-FELDER.md neu erzeugen: haltdrill felder"


def test_feldreferenz_ohne_ungeschuetzte_zeichen():
    for zeile in (DOCS / "INVENTAR-FELDER.md").read_text("utf-8").splitlines():
        if zeile.startswith("| `"):
            assert len(re.findall(r"(?<!\\)\|", zeile)) == 6, zeile  # 5 Spalten
            ohne_code = re.sub(r"`[^`]*`", "", zeile)
            assert "<" not in ohne_code, zeile


def test_anleitung_nennt_alle_rueckgabewerte_und_befehle():
    text = (DOCS / "DRILL-ANLEITUNG.md").read_text("utf-8")
    werte = sorted([*CODE.values(), CODE_INVENTAR, CODE_ABBRUCH])
    zeile = next(z for z in text.splitlines() if z.startswith("**Rückgabewerte**"))
    absatz = text[text.index(zeile):].split("\n\n")[0]
    assert [int(w) for w in re.findall(r"(\d) [^\W\d]", absatz)] == werte
    befehle = parser()._subparsers._group_actions[0].choices
    for befehl in ("pruefe-inventar", "drill", "bericht", "faellig"):
        assert befehl in befehle and f"haltdrill {befehl}" in text
    for verweis in re.findall(r"\]\(([A-Z-]+\.md)\)", text):
        assert (DOCS / verweis).exists(), verweis
