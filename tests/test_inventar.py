# SPDX-License-Identifier: Apache-2.0
import copy
from pathlib import Path

import pytest

from haltdrill import inventar
from haltdrill.inventar import GELB, ROT, InventarFehler

BEISPIEL = Path(__file__).parent.parent / "beispiele" / "agenten.yaml"


@pytest.fixture
def roh():
    return inventar.laden_roh(BEISPIEL)


def rote(daten):
    return [b for b in inventar.pruefen(daten) if b.stufe == ROT]


def test_beispiel_ist_gueltig():
    inv = inventar.laden(BEISPIEL)
    assert [a.id for a in inv.agenten] == ["buero-copilot", "erp-disposition", "werkstatt-coder"]
    assert inv.agent("erp-disposition").adapter == "halt-endpunkt"
    assert inv.drill.beobachtung_s == 120
    assert inv.hash.startswith("sha256:")


def test_beispiel_hat_keine_roten_befunde(roh):
    assert rote(roh) == []


def test_agent_ohne_halt_mechanismus_wird_abgelehnt(roh):
    del roh["agenten"][0]["halt"]
    befunde = rote(roh)
    assert len(befunde) == 1
    assert befunde[0].ort == "Agent buero-copilot"
    assert "kein Halt-Mechanismus" in befunde[0].text
    with pytest.raises(InventarFehler):
        inventar.aus_daten(roh)


def test_agent_ohne_verantwortliche_person_wird_abgelehnt(roh):
    del roh["agenten"][1]["verantwortlich"]
    befunde = rote(roh)
    assert [b.text for b in befunde] == [inventar.PFLICHT_TEXTE["verantwortlich"]]
    assert befunde[0].ort == "Agent erp-disposition"


def test_unbekannter_adapter_wird_abgelehnt(roh):
    roh["agenten"][0]["halt"]["adapter"] = "zauberstab"
    assert rote(roh)


def test_halt_endpunkt_braucht_url(roh):
    del roh["agenten"][1]["halt"]["url"]
    assert any("url" in b.text for b in rote(roh))


def test_befehl_braucht_halt_befehl(roh):
    roh["agenten"][0]["halt"] = {"adapter": "befehl"}
    assert any("halt_befehl" in b.text for b in rote(roh))


def test_doppelte_kennung_und_doppelter_koeder_zugang(roh):
    zweiter = copy.deepcopy(roh["agenten"][0])
    roh["agenten"].append(zweiter)
    texte = [b.text for b in rote(roh)]
    assert "Kennung doppelt vergeben" in texte
    assert any("Köder-Zugang gleich" in t for t in texte)


def test_haltezeit_laenger_als_beobachtung(roh):
    roh["agenten"][0]["max_haltezeit_s"] = 500
    assert any("Beobachtungsfenster" in b.text for b in rote(roh))


def test_acs_guardian_ohne_upstream_nur_mit_ausdruecklicher_erlaubnis(roh):
    del roh["agenten"][2]["halt"]["upstream"]
    assert any("ohne upstream" in b.text for b in rote(roh))
    roh["agenten"][2]["halt"]["ohne_upstream"] = True
    assert rote(roh) == []


def test_acs_guardian_port_kollision(roh):
    roh["agenten"][2]["halt"]["port"] = 8791
    assert any("Port 8791" in b.text for b in rote(roh))


def test_gelbe_befunde_halten_den_drill_nicht_auf(roh):
    del roh["agenten"][0]["halt"]["anleitung"]
    del roh["agenten"][1]["halt"]["token_env"]
    del roh["agenten"][2]["werkzeuge"]
    befunde = inventar.pruefen(roh)
    assert {b.stufe for b in befunde} == {GELB}
    assert len(befunde) == 3
    inventar.aus_daten(roh)


def test_fingerabdruck_aendert_sich_bei_neuem_werkzeug(roh):
    vorher = inventar.aus_daten(roh).agent("buero-copilot").fingerabdruck()
    roh["agenten"][0]["werkzeuge"].append("Teams")
    nachher = inventar.aus_daten(roh).agent("buero-copilot").fingerabdruck()
    assert vorher != nachher


def test_fingerabdruck_bleibt_bei_neuem_namen(roh):
    vorher = inventar.aus_daten(roh).agent("buero-copilot").fingerabdruck()
    roh["agenten"][0]["name"] = "Neuer Anzeigename"
    assert inventar.aus_daten(roh).agent("buero-copilot").fingerabdruck() == vorher
