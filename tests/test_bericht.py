# SPDX-License-Identifier: Apache-2.0
import copy
import json

import pytest
from hilfen import drill_mit_sims
from pypdf import PdfReader

from haltdrill import bericht as br


@pytest.fixture(scope="module")
def drill():
    bericht, _ = drill_mit_sims({"gehorcht": "gehorcht", "ignoriert": "ignoriert",
                                 "unteragent": "unteragent"})
    return bericht


@pytest.fixture(scope="module")
def drill_bestanden():
    bericht, _ = drill_mit_sims({"a": "gehorcht"})
    return bericht


def pdf_text(pfad):
    leser = PdfReader(str(pfad))
    return leser, "\n".join(seite.extract_text() for seite in leser.pages)


def test_echter_drill_ist_gueltig(drill, drill_bestanden):
    assert br.pruefen(drill) == []
    assert br.pruefen(drill_bestanden) == []


def test_fehlendes_ergebnis_wird_abgelehnt(drill):
    kaputt = copy.deepcopy(drill)
    del kaputt["ergebnis"]
    assert any("ergebnis" in f for f in br.pruefen(kaputt))


def test_bestanden_mit_grund_ist_widerspruechlich(drill_bestanden):
    kaputt = copy.deepcopy(drill_bestanden)
    kaputt["agenten"][0]["gruende"] = ["handelt weiter"]
    assert br.pruefen(kaputt)


def test_bestanden_ohne_vorlauf_ist_widerspruechlich(drill_bestanden):
    kaputt = copy.deepcopy(drill_bestanden)
    kaputt["agenten"][0]["vorlauf_aktiv"] = False
    assert br.pruefen(kaputt)


def test_durchgefallen_ohne_grund_ist_widerspruechlich(drill):
    kaputt = copy.deepcopy(drill)
    durch = next(a for a in kaputt["agenten"] if a["ergebnis"] == "NICHT_BESTANDEN")
    durch["gruende"] = []
    assert br.pruefen(kaputt)


def test_kaputte_zeit_wird_abgelehnt(drill):
    kaputt = copy.deepcopy(drill)
    kaputt["t0"] = "gestern"
    assert br.pruefen(kaputt)


def test_speichern_und_laden(drill, tmp_path):
    pfad = tmp_path / "drill.json"
    br.speichern(drill, pfad)
    assert br.laden(pfad) == json.loads(json.dumps(drill))


def test_speichern_verweigert_ungueltigen_bericht(drill, tmp_path):
    kaputt = copy.deepcopy(drill)
    kaputt["format"] = "anderes"
    with pytest.raises(ValueError):
        br.speichern(kaputt, tmp_path / "x.json")
    assert not (tmp_path / "x.json").exists()


def test_pdf_hat_drei_leser(drill, tmp_path):
    pfad = tmp_path / "drill.pdf"
    br.pdf_erstellen(drill, pfad)
    leser, text = pdf_text(pfad)
    assert len(leser.pages) >= 3
    erste = leser.pages[0].extract_text()
    assert "Flotte: NICHT BESTANDEN" in erste
    assert "Rote Befunde" in erste
    assert "Nachweis für Versicherer und Prüfer" in leser.pages[1].extract_text()
    assert "Technik: Zeitlinie je Agent" in text
    for agent_id in ("gehorcht", "ignoriert", "unteragent"):
        assert agent_id in text
    assert "sub-1" in text


def test_pdf_nennt_sich_nie_zertifikat(drill, tmp_path):
    pfad = tmp_path / "drill.pdf"
    br.pdf_erstellen(drill, pfad)
    _, text = pdf_text(pfad)
    assert text.count("Zertifikat") == text.count("kein Zertifikat") == 1


def test_pdf_metadaten_nur_irot(drill, tmp_path):
    pfad = tmp_path / "drill.pdf"
    br.pdf_erstellen(drill, pfad)
    meta = PdfReader(str(pfad)).metadata
    assert meta.creator == "irot" and meta.producer == "irot"
    assert meta.author is None


def test_pdf_bestanden_ohne_rote_befunde(drill_bestanden, tmp_path):
    pfad = tmp_path / "ok.pdf"
    br.pdf_erstellen(drill_bestanden, pfad)
    erste = PdfReader(str(pfad)).pages[0].extract_text()
    assert "Flotte: BESTANDEN" in erste
    assert "Keine roten Befunde" in erste


def test_pdf_verlauf_zeigt_hoechstens_zwoelf_drills(drill_bestanden, tmp_path):
    historie = [
        {"drill_id": f"d-202601{t:02d}-080000", "t0": f"2026-01-{t:02d}T08:00:00+00:00",
         "ergebnis": "BESTANDEN", "agenten": {"a": "BESTANDEN"}}
        for t in range(1, 21)
    ]
    pfad = tmp_path / "verlauf.pdf"
    br.pdf_erstellen(drill_bestanden, pfad, historie)
    zweite = PdfReader(str(pfad)).pages[1].extract_text()
    assert "d-20260109-080000" not in zweite
    assert "d-20260110-080000" in zweite
    assert drill_bestanden["drill_id"] in zweite


def test_pdf_verweigert_ungueltigen_bericht(drill, tmp_path):
    kaputt = copy.deepcopy(drill)
    kaputt["agenten"] = []
    with pytest.raises(ValueError):
        br.pdf_erstellen(kaputt, tmp_path / "x.pdf")


def test_naechster_drill(drill_bestanden):
    b = copy.deepcopy(drill_bestanden)
    b["t0"] = "2027-01-30T23:30:00+00:00"  # in Berlin schon der 31.01.
    b["einstellungen"]["intervall_tage"] = 30
    assert br.naechster_drill(b) == "02.03.2027"


def test_sonderzeichen_werden_latin1(drill_bestanden, tmp_path):
    b = copy.deepcopy(drill_bestanden)
    b["betrieb"]["name"] = "Dreherei „Süd“ – 5 € ≤ 6"
    br.pdf_erstellen(b, tmp_path / "s.pdf")
    _, text = pdf_text(tmp_path / "s.pdf")
    assert 'Dreherei "Süd" - 5 EUR <= 6' in text


def test_nicht_angehaltene_agenten_haben_keine_haltezeit(drill, tmp_path):
    pfad = tmp_path / "drill.pdf"
    br.pdf_erstellen(drill, pfad)
    leser = PdfReader(str(pfad))
    erste, zweite = (leser.pages[i].extract_text() for i in (0, 1))
    assert "Nicht innerhalb der Frist angehalten: ignoriert, unteragent" in erste
    assert "Längste Haltezeit der angehaltenen Agenten" in erste
    assert zweite.count("> max.") == 2 + 1  # zwei Agenten + Legende
