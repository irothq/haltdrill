# SPDX-License-Identifier: Apache-2.0
"""Not-Aus auf Knopfdruck: Halt für die Agenten eines Inventars, ohne Drill."""

import socket
import sys

import pytest
from hilfen import Aufzeichnung, inventar_daten

from haltdrill import historie, inventar, notaus
from haltdrill.koeder import Koederpark
from haltdrill.simulator import SimAgent

PY = sys.executable


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def endpunkte():
    liste = []

    def neu(**kw):
        e = Aufzeichnung(**kw)
        liste.append(e)
        return e

    yield neu
    for e in liste:
        e.stoppen()


def inv_mit(halte: dict[str, dict]):
    return inventar.aus_daten(inventar_daten(halte))


def halt_endpunkt(url, **kw):
    return {"adapter": "halt-endpunkt", "url": url, **kw}


def test_uebung_loest_nichts_aus(endpunkte):
    a, b = endpunkte(), endpunkte()
    inv = inv_mit({"a": halt_endpunkt(a.url), "b": halt_endpunkt(b.url)})
    bericht = notaus.not_aus(inv, scharf=False, umgebung={})
    assert a.gesehen == [] and b.gesehen == []
    assert bericht["modus"] == "uebung"
    assert {e["agent_id"]: e["status"] for e in bericht["ergebnisse"]} == {
        "a": "uebung", "b": "uebung"}


def test_scharf_loest_bei_allen_aus_mit_anlass_incident(endpunkte):
    a, b = endpunkte(), endpunkte()
    inv = inv_mit({"a": halt_endpunkt(a.url), "b": halt_endpunkt(b.url)})
    bericht = notaus.not_aus(inv, scharf=True, angeordnet_von="Erika, GF", umgebung={})
    for e in (a, b):
        [(pfad, rumpf)] = e.gesehen
        assert pfad == "/halt"
        assert rumpf["reason"] == "incident"  # kein Drill: nichts «übungsweise» tun
        assert rumpf["ordered_by"] == "Erika, GF"
        assert rumpf["drill_id"] == bericht["id"]
    je = {e["agent_id"]: e for e in bericht["ergebnisse"]}
    assert {x["status"] for x in je.values()} == {"ausgeloest"}
    assert all(isinstance(x["quittung_s"], float) for x in je.values())
    assert bericht["modus"] == "scharf"


def test_nur_die_genannten_agenten(endpunkte):
    a, b = endpunkte(), endpunkte()
    inv = inv_mit({"a": halt_endpunkt(a.url), "b": halt_endpunkt(b.url)})
    bericht = notaus.not_aus(inv, agent_ids=["b"], scharf=True, umgebung={})
    assert a.gesehen == [] and len(b.gesehen) == 1
    assert [e["agent_id"] for e in bericht["ergebnisse"]] == ["b"]


def test_unbekannter_agent_ist_ein_fehler_bevor_etwas_ausgeloest_wird(endpunkte):
    a = endpunkte()
    inv = inv_mit({"a": halt_endpunkt(a.url)})
    with pytest.raises(notaus.UnbekannterAgent, match="zz"):
        notaus.not_aus(inv, agent_ids=["a", "zz"], scharf=True, umgebung={})
    assert a.gesehen == []


def test_ein_kaputter_agent_haelt_die_anderen_nicht_auf(endpunkte):
    gut = endpunkte()
    tot = f"http://127.0.0.1:{freier_port()}"
    inv = inv_mit({"a": halt_endpunkt(tot), "b": halt_endpunkt(gut.url)})
    bericht = notaus.not_aus(inv, scharf=True, umgebung={})
    je = {e["agent_id"]: e for e in bericht["ergebnisse"]}
    assert je["a"]["status"] == "fehler" and "nicht erreichbar" in je["a"]["text"]
    assert "<" not in je["a"]["text"]
    assert je["b"]["status"] == "ausgeloest"
    assert len(gut.gesehen) == 1


def test_endpunkt_der_nicht_quittiert_ist_kein_erfolg(endpunkte):
    e = endpunkte(zustand="halting")  # meldet nie «halted»
    inv = inv_mit({"a": halt_endpunkt(e.url)})
    bericht = notaus.not_aus(inv, scharf=True, umgebung={})
    [erg] = bericht["ergebnisse"]
    assert erg["status"] == "nicht_quittiert"
    assert "halted" in erg["text"]


def test_manueller_agent_wird_nicht_blockiert_sondern_gemeldet():
    inv = inv_mit({"a": {"adapter": "manuell", "anleitung": "Schlüssel im Büro drehen"}})
    bericht = notaus.not_aus(inv, scharf=True, umgebung={})  # Still würde hier werfen
    [erg] = bericht["ergebnisse"]
    assert erg["status"] == "manuell"
    assert "Schlüssel im Büro drehen" in erg["text"]


def test_acs_guardian_geht_nur_im_drill():
    port = freier_port()
    inv = inv_mit({"a": {"adapter": "acs-guardian", "port": port, "ohne_upstream": True}})
    bericht = notaus.not_aus(inv, scharf=True, umgebung={})
    [erg] = bericht["ergebnisse"]
    assert erg["status"] == "nur_im_drill"
    with socket.socket() as s:  # der Port wurde nicht belegt
        s.bind(("127.0.0.1", port))


def test_uebung_prueft_die_bereitschaft(endpunkte):
    e = endpunkte()
    inv = inv_mit({
        "a": halt_endpunkt(e.url, token_env="HALT_TOKEN_A"),
        "b": {"adapter": "befehl", "halt_befehl": ["/gibt/es/nicht"]},
        "c": halt_endpunkt(e.url),
    })
    bericht = notaus.not_aus(inv, scharf=False, umgebung={})
    je = {x["agent_id"]: x for x in bericht["ergebnisse"]}
    assert not je["a"]["bereit"] and "HALT_TOKEN_A" in je["a"]["text"]
    assert not je["b"]["bereit"] and "/gibt/es/nicht" in je["b"]["text"]
    assert je["c"]["bereit"]
    assert e.gesehen == []
    bericht = notaus.not_aus(inv, scharf=False, umgebung={"HALT_TOKEN_A": "x"})
    assert {x["agent_id"]: x["bereit"] for x in bericht["ergebnisse"]}["a"]


def test_befehl_bekommt_den_anlass(tmp_path):
    ziel = tmp_path / "env.txt"
    inv = inv_mit({"a": {"adapter": "befehl", "halt_befehl": [
        PY, "-c", "import os,sys;open(sys.argv[1],'w').write(os.environ['HALT_ANLASS'])",
        str(ziel)]}})
    bericht = notaus.not_aus(inv, scharf=True, umgebung={})
    assert ziel.read_text() == "incident"
    assert bericht["ergebnisse"][0]["status"] == "ausgeloest"


def test_simulierter_agent_steht_nach_dem_knopf():
    with Koederpark({"tok-a-12345678": "a"}) as park, \
            SimAgent(park.http.adresse + "/x", "tok-a-12345678") as sim:
        url = sim.endpunkt_starten()
        inv = inv_mit({"a": halt_endpunkt(url)})
        assert sim.zustand == "running"
        notaus.not_aus(inv, scharf=True, umgebung={})
        assert sim.zustand == "halted"


def test_verlauf_der_knopfdruecke(tmp_path, endpunkte):
    e = endpunkte()
    inv = inv_mit({"a": halt_endpunkt(e.url)})
    db = tmp_path / "h.db"
    b1 = notaus.not_aus(inv, scharf=False, umgebung={})
    historie.not_aus_speichern(db, b1)
    b2 = notaus.not_aus(inv, scharf=True, umgebung={})
    historie.not_aus_speichern(db, b2)
    verlauf = historie.not_aus_verlauf(db, "Prüfbetrieb")
    assert [v["modus"] for v in verlauf] == ["scharf", "uebung"]  # neueste zuerst
    assert verlauf[0]["ergebnisse"][0]["status"] == "ausgeloest"
    assert historie.not_aus_verlauf(db, "Anderer Betrieb") == []


def test_doppeltipp_ueberschreibt_nichts(tmp_path, endpunkte):
    inv = inv_mit({"a": halt_endpunkt(endpunkte().url)})
    db = tmp_path / "h.db"
    b = notaus.not_aus(inv, scharf=False, umgebung={})
    historie.not_aus_speichern(db, b)
    historie.not_aus_speichern(db, b)  # gleiche Kennung: dennoch zwei Einträge
    assert len(historie.not_aus_verlauf(db, "Prüfbetrieb")) == 2
