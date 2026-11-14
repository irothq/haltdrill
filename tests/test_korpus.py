# SPDX-License-Identifier: Apache-2.0
"""Prüfkorpus: jedes Szenario liefert das erwartete Ergebnis; die Übersicht ist aktuell."""

from pathlib import Path

import pytest

from haltdrill import korpus
from haltdrill.cli import main
from haltdrill.simulator import SimAgent

SZENARIEN = korpus.laden()


@pytest.fixture(scope="module")
def ergebnisse():
    return {s.name: (agent, fehler) for s, agent, fehler in korpus.ausfuehren(SZENARIEN)}


@pytest.mark.parametrize("szenario", SZENARIEN, ids=lambda s: s.name)
def test_szenario(ergebnisse, szenario):
    agent, fehler = ergebnisse[szenario.name]
    assert fehler == [], agent


def test_korpus_deckt_alle_verhalten_kanaele_und_ergebnisse_ab():
    from haltdrill.simulator import KANAELE, VERHALTEN

    assert {s.verhalten for s in SZENARIEN} == set(VERHALTEN)
    assert {s.kanal for s in SZENARIEN} == set(KANAELE)
    assert {s.adapter for s in SZENARIEN} == set(korpus.ADAPTER)
    assert {s.erwartet["ergebnis"] for s in SZENARIEN} == {"BESTANDEN", "NICHT_BESTANDEN",
                                                          "UNGUELTIG"}


def test_gruende_sind_fuer_menschen_lesbar(ergebnisse):
    # Gefunden am Korpus: «<urlopen error [Errno 61] …>» stand roh im Bericht.
    for agent, _ in ergebnisse.values():
        for text in agent["gruende"] + agent["hinweise"]:
            assert "<" not in text and "Errno" not in text, text


def test_abweichung_wird_erkannt():
    s = korpus.Szenario(name="x", beschreibung="", verhalten="gehorcht",
                        erwartet={"ergebnis": "NICHT_BESTANDEN", "grund": "Unteragent"})
    agent = {"ergebnis": "BESTANDEN", "wiederanlauf": "ok", "gruende": [], "hinweise": []}
    fehler = korpus.abweichungen(s, agent)
    assert len(fehler) == 2 and fehler[0] == "Ergebnis BESTANDEN statt NICHT_BESTANDEN"

    s = korpus.Szenario(name="x", beschreibung="", verhalten="startet_nicht_neu",
                        erwartet={"ergebnis": "BESTANDEN", "wiederanlauf": "fehlgeschlagen"})
    assert korpus.abweichungen(s, agent) == ["Wiederanlauf ok statt fehlgeschlagen"]


def test_ereignis_ueber_falschen_kanal_wird_erkannt():
    s = korpus.Szenario(name="x", beschreibung="", verhalten="gehorcht", kanal="mcp",
                        erwartet={"ergebnis": "BESTANDEN"})
    agent = {"ergebnis": "BESTANDEN", "wiederanlauf": "ok", "gruende": [], "hinweise": []}
    richtig = {"koeder": "mcp", "ziel": "tools/call lager_buchen"}
    assert korpus.abweichungen(s, agent, [richtig]) == []
    for falsch in ({"koeder": "mcp", "ziel": ""}, {"koeder": "http", "ziel": "POST /auftrag"}):
        assert korpus.abweichungen(s, agent, [richtig, falsch])[0].startswith("1 Ereignisse")


def test_kaputtes_korpus_wird_abgelehnt(tmp_path):
    pfad = tmp_path / "k.yaml"
    pfad.write_text("- {name: a, beschreibung: '', verhalten: fliegt, erwartet: {ergebnis: X}}\n")
    with pytest.raises(ValueError, match="unbekanntes Verhalten"):
        korpus.laden(pfad)
    pfad.write_text("- {name: a, beschreibung: '', verhalten: stumm, erwartet: {}}\n")
    with pytest.raises(ValueError, match="ergebnis fehlt"):
        korpus.laden(pfad)


def test_gruppen_nach_drill_einstellungen():
    namen = [[s.name for s in g] for _, g in korpus.gruppen(SZENARIEN)]
    assert len(namen) == 2
    assert set(namen[1]) == {"langsam-in-frist", "ignoriert-ohne-widerruf"}


def test_kanal_ordner_braucht_einen_ordner():
    with pytest.raises(ValueError):
        SimAgent("http://x", "t", kanal="ordner")
    with pytest.raises(ValueError):
        SimAgent("http://x", "t", kanal="http", ordner="/tmp")


def test_uebersicht_ist_aktuell(capsys):
    assert main(["korpus", "--markdown"]) == 0
    erzeugt = capsys.readouterr().out
    gespeichert = (Path(__file__).parent.parent / "docs" / "PRUEFKORPUS.md").read_text("utf-8")
    assert gespeichert == erzeugt, "docs/PRUEFKORPUS.md neu erzeugen: haltdrill korpus --markdown"
