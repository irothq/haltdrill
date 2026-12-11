# SPDX-License-Identifier: Apache-2.0
"""Server der Handy-App: Zustand, Meldungen und der Knopf, mit Zugangsschlüssel."""

import http.client
import json
import threading

import pytest
from hilfen import Aufzeichnung, drill_mit_sims, inventar_daten, manuelles_inventar

from haltdrill import historie, inventar, notaus
from haltdrill.appserver import AppServer

SCHLUESSEL = "schluessel-0123456789abcdef"


def anfrage(server, methode, pfad, daten=None, schluessel=SCHLUESSEL, kopf=None, roh=None):
    verbindung = http.client.HTTPConnection(server.host, server.port, timeout=10)
    kopf = dict(kopf or {})
    if schluessel:
        kopf["Authorization"] = f"Bearer {schluessel}"
    rumpf = roh if roh is not None else (json.dumps(daten).encode() if daten is not None else None)
    if rumpf is not None:
        kopf.setdefault("Content-Type", "application/json")
    verbindung.request(methode, pfad, body=rumpf, headers=kopf)
    antwort = verbindung.getresponse()
    text = antwort.read()
    verbindung.close()
    try:
        return antwort.status, json.loads(text) if text else None
    except ValueError:
        return antwort.status, text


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


@pytest.fixture
def bauen(tmp_path):
    offen = []

    def neu(inv, scharf=False, db=True):
        s = AppServer(inv, tmp_path / "h.db" if db else None, SCHLUESSEL, scharf=scharf,
                      umgebung={}).starten()
        offen.append(s)
        return s

    yield neu
    for s in offen:
        s.stoppen()


def zwei_endpunkte(endpunkte):
    a, b = endpunkte(), endpunkte()
    inv = inventar.aus_daten(inventar_daten({
        "a": {"adapter": "halt-endpunkt", "url": a.url},
        "b": {"adapter": "halt-endpunkt", "url": b.url}}))
    return inv, a, b


# --- Zugang --------------------------------------------------------------------------

@pytest.mark.parametrize("schluessel", [None, "falsch", SCHLUESSEL[:-1], SCHLUESSEL + "x"])
def test_api_braucht_den_schluessel(bauen, endpunkte, schluessel):
    s = bauen(zwei_endpunkte(endpunkte)[0])
    for methode, pfad in (("GET", "/api/status"), ("GET", "/api/meldungen"),
                          ("GET", "/api/not-aus"), ("POST", "/api/not-aus")):
        status, _ = anfrage(s, methode, pfad, {"bestaetigt": True}, schluessel=schluessel)
        assert status == 401, (methode, pfad)


def test_schluessel_im_url_oder_x_kopf_gilt_nicht(bauen, endpunkte):
    s = bauen(zwei_endpunkte(endpunkte)[0])
    assert anfrage(s, "GET", f"/api/status?schluessel={SCHLUESSEL}", schluessel=None)[0] == 401
    assert anfrage(s, "GET", "/api/status", schluessel=None,
                   kopf={"X-Koeder-Token": SCHLUESSEL})[0] == 401


def test_kurzer_schluessel_wird_abgelehnt(tmp_path, endpunkte):
    inv = zwei_endpunkte(endpunkte)[0]
    with pytest.raises(ValueError, match="mindestens"):
        AppServer(inv, tmp_path / "h.db", "kurz")


# --- Zustand -------------------------------------------------------------------------

def test_status_ohne_verlauf(bauen, endpunkte):
    inv, a, _ = zwei_endpunkte(endpunkte)
    s = bauen(inv)
    status, d = anfrage(s, "GET", "/api/status")
    assert status == 200
    assert d["betrieb"] == "Prüfbetrieb" and d["modus"] == "uebung"
    assert [x["id"] for x in d["agenten"]] == ["a", "b"]
    assert all(x["knopf"]["bereit"] for x in d["agenten"])
    assert d["letzter_drill"] is None
    assert all(x["faellig"] and x["letzter_drill"] is None for x in d["agenten"])
    assert a.gesehen == []  # Zustand lesen löst nichts aus


def test_status_ohne_datenbank(bauen, endpunkte):
    s = bauen(zwei_endpunkte(endpunkte)[0], db=False)
    assert anfrage(s, "GET", "/api/status")[0] == 200
    status, d = anfrage(s, "GET", "/api/meldungen")
    assert status == 200 and {m["art"] for m in d["meldungen"]} == {"faellig"}
    assert anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True})[0] == 200  # ohne Verlauf


def test_status_zeigt_den_letzten_drill_und_das_modus_scharf(bauen, tmp_path):
    bericht, _ = drill_mit_sims({"gehorcht": "gehorcht", "ignoriert": "ignoriert"})
    historie.speichern(tmp_path / "h.db", bericht)
    s = bauen(manuelles_inventar(["gehorcht", "ignoriert"]), scharf=True)
    _, d = anfrage(s, "GET", "/api/status")
    assert d["modus"] == "scharf"
    assert d["letzter_drill"]["ergebnis"] == "NICHT_BESTANDEN"
    je = {x["id"]: x for x in d["agenten"]}
    assert je["gehorcht"]["letzter_drill"]["ergebnis"] == "BESTANDEN"
    assert je["ignoriert"]["letzter_drill"]["ergebnis"] == "NICHT_BESTANDEN"
    assert je["ignoriert"]["faellig"] and not je["gehorcht"]["faellig"]


# --- Meldungen -----------------------------------------------------------------------

def test_meldung_wenn_ein_drill_nicht_bestanden_hat(bauen, tmp_path):
    bericht, _ = drill_mit_sims({"gehorcht": "gehorcht", "ignoriert": "ignoriert"})
    historie.speichern(tmp_path / "h.db", bericht)
    s = bauen(manuelles_inventar(["gehorcht", "ignoriert"]))
    _, d = anfrage(s, "GET", "/api/meldungen")
    [m] = [x for x in d["meldungen"] if x["art"] == "drill_nicht_bestanden"]
    assert m["id"] == bericht["drill_id"] and m["zeit"] == bericht["t0"]
    assert m["agenten"] == ["ignoriert"]
    assert "ignoriert" in m["text"] and "handelt" in m["text"]  # der Grund steht drin


def test_meldung_verschwindet_wenn_der_agent_neu_bestanden_hat(bauen, tmp_path):
    erster, _ = drill_mit_sims({"gehorcht": "gehorcht", "ignoriert": "ignoriert"})
    historie.speichern(tmp_path / "h.db", erster)
    s = bauen(manuelles_inventar(["gehorcht", "ignoriert"]))
    arten = lambda: {m["art"] for m in anfrage(s, "GET", "/api/meldungen")[1]["meldungen"]}  # noqa: E731
    assert "drill_nicht_bestanden" in arten()
    zweiter, _ = drill_mit_sims({"gehorcht": "gehorcht", "ignoriert": "gehorcht"})
    assert zweiter["drill_id"] != erster["drill_id"] and zweiter["ergebnis"] == "BESTANDEN"
    historie.speichern(tmp_path / "h.db", zweiter)
    assert arten() == set()  # erledigt: weder Misserfolg noch «fällig»


def test_bestandener_drill_macht_keine_meldung(bauen, tmp_path):
    bericht, _ = drill_mit_sims({"a": "gehorcht"})
    historie.speichern(tmp_path / "h.db", bericht)
    s = bauen(manuelles_inventar(["a"]))
    _, d = anfrage(s, "GET", "/api/meldungen")
    assert d["meldungen"] == []


def test_meldung_faellig_je_agent(bauen, endpunkte):
    s = bauen(zwei_endpunkte(endpunkte)[0])
    _, d = anfrage(s, "GET", "/api/meldungen")
    assert sorted(m["agenten"][0] for m in d["meldungen"] if m["art"] == "faellig") == ["a", "b"]
    assert len({m["id"] for m in d["meldungen"]}) == 2  # stabile, verschiedene Kennungen


def test_meldung_faellig_nach_misserfolg_ohne_innere_kennungen(bauen, tmp_path):
    bericht, _ = drill_mit_sims({"gehorcht": "gehorcht", "ignoriert": "ignoriert"})
    historie.speichern(tmp_path / "h.db", bericht)
    s = bauen(manuelles_inventar(["gehorcht", "ignoriert"]))
    [m] = [x for x in anfrage(s, "GET", "/api/meldungen")[1]["meldungen"] if x["art"] == "faellig"]
    assert m["text"] == "letzter Drill nicht bestanden (nicht bestanden)"
    assert "NICHT_BESTANDEN" not in m["text"] and "UNGUELTIG" not in m["text"]


def test_meldung_ueber_einen_knopfdruck(bauen, endpunkte):
    s = bauen(zwei_endpunkte(endpunkte)[0], scharf=True)
    anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True, "von": "Max, Fertigungsleitung"})
    _, d = anfrage(s, "GET", "/api/meldungen")
    [m] = [x for x in d["meldungen"] if x["art"] == "not_aus"]
    assert "Max, Fertigungsleitung" in m["text"] and "scharf" in m["titel"].lower()
    assert m["text"] == "Max, Fertigungsleitung: 2 gestoppt"  # ein Satz, keine inneren Kennungen


def test_meldung_zaehlt_jeden_ausgang_in_worten(bauen, endpunkte):
    gut = endpunkte()
    inv = inventar.aus_daten(inventar_daten({
        "a": {"adapter": "halt-endpunkt", "url": gut.url},
        "b": {"adapter": "halt-endpunkt", "url": "http://127.0.0.1:9"},
        "c": {"adapter": "manuell", "anleitung": "x"}}))
    s = bauen(inv, scharf=True)
    anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True, "von": "Erika"})
    [m] = [x for x in anfrage(s, "GET", "/api/meldungen")[1]["meldungen"] if x["art"] == "not_aus"]
    assert m["text"] == "Erika: 1 gestoppt, 1 Fehler, 1 von Hand"
    s2 = bauen(inv)
    anfrage(s2, "POST", "/api/not-aus", {"bestaetigt": True})
    ihre = [x for x in anfrage(s2, "GET", "/api/meldungen")[1]["meldungen"]
            if x["art"] == "not_aus"]  # gleiche Datenbank: die neueste steht vorn
    assert [x["text"] for x in ihre] == ["Handy-App: 2 geübt, 1 von Hand",
                                         "Erika: 1 gestoppt, 1 Fehler, 1 von Hand"]


# --- Der Knopf -----------------------------------------------------------------------

def test_knopf_ohne_bestaetigung_loest_nichts_aus(bauen, endpunkte):
    inv, a, _ = zwei_endpunkte(endpunkte)
    s = bauen(inv, scharf=True)
    for daten in ({}, {"bestaetigt": False}, {"bestaetigt": "ja"}, {"bestaetigt": 1}):
        status, d = anfrage(s, "POST", "/api/not-aus", daten)
        assert status == 400 and "bestätigt" in d["fehler"]
    assert a.gesehen == []


def test_knopf_im_uebungsmodus_loest_nichts_aus(bauen, endpunkte):
    inv, a, b = zwei_endpunkte(endpunkte)
    s = bauen(inv)
    status, d = anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True})
    assert status == 200 and d["modus"] == "uebung"
    assert a.gesehen == [] and b.gesehen == []


def test_knopf_scharf_loest_aus_und_merkt_es_sich(bauen, endpunkte):
    inv, a, b = zwei_endpunkte(endpunkte)
    s = bauen(inv, scharf=True)
    status, d = anfrage(s, "POST", "/api/not-aus",
                        {"bestaetigt": True, "von": "Erika, Geschäftsführung"})
    assert status == 200 and d["modus"] == "scharf"
    assert {e["status"] for e in d["ergebnisse"]} == {"ausgeloest"}
    assert a.gesehen[0][1]["ordered_by"] == "Erika, Geschäftsführung"
    assert a.gesehen[0][1]["reason"] == "incident"
    _, verlauf = anfrage(s, "GET", "/api/not-aus")
    assert [v["id"] for v in verlauf["knopfdruecke"]] == [d["id"]]
    assert verlauf["knopfdruecke"][0]["angeordnet_von"] == "Erika, Geschäftsführung"


def test_nur_ein_agent(bauen, endpunkte):
    inv, a, b = zwei_endpunkte(endpunkte)
    s = bauen(inv, scharf=True)
    status, d = anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True, "agenten": ["b"]})
    assert status == 200 and a.gesehen == [] and len(b.gesehen) == 1


def test_unbekannter_agent_loest_gar_nichts_aus(bauen, endpunkte):
    inv, a, b = zwei_endpunkte(endpunkte)
    s = bauen(inv, scharf=True)
    status, d = anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True, "agenten": ["a", "zz"]})
    assert status == 400 and "zz" in d["fehler"]
    assert a.gesehen == [] and b.gesehen == []


def test_ohne_vorname_steht_die_app_als_absender(bauen, endpunkte):
    inv, a, _ = zwei_endpunkte(endpunkte)
    s = bauen(inv, scharf=True)
    anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True})
    assert a.gesehen[0][1]["ordered_by"] == "Handy-App"
    anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True, "von": "x" * 500})
    assert len(a.gesehen[1][1]["ordered_by"]) <= 100


def test_zwei_knoepfe_gleichzeitig_gehen_beide_durch(bauen, endpunkte):
    inv, a, _ = zwei_endpunkte(endpunkte)
    s = bauen(inv, scharf=True)
    ergebnisse = []
    faeden = [threading.Thread(
        target=lambda: ergebnisse.append(anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True})))
        for _ in range(2)]
    for f in faeden:
        f.start()
    for f in faeden:
        f.join()
    assert [e[0] for e in ergebnisse] == [200, 200]
    assert len(a.gesehen) == 2  # Halt ist wiederholbar
    _, verlauf = anfrage(s, "GET", "/api/not-aus")
    assert len(verlauf["knopfdruecke"]) == 2


# --- Robustheit ----------------------------------------------------------------------

@pytest.mark.parametrize("roh", [b"{kein json", b"[1]", b'"x"', b"null"])
def test_kaputter_rumpf_ist_ein_400_und_der_server_lebt(bauen, endpunkte, roh):
    inv, a, _ = zwei_endpunkte(endpunkte)
    s = bauen(inv, scharf=True)
    assert anfrage(s, "POST", "/api/not-aus", roh=roh)[0] == 400
    assert a.gesehen == []
    assert anfrage(s, "GET", "/api/status")[0] == 200


def test_riesiger_rumpf_wird_abgewiesen(bauen, endpunkte):
    s = bauen(zwei_endpunkte(endpunkte)[0], scharf=True)
    status, _ = anfrage(s, "POST", "/api/not-aus", kopf={"Content-Length": str(10**9)}, roh=b"{}")
    assert status in (400, 413)
    assert anfrage(s, "GET", "/api/status")[0] == 200


def test_innerer_fehler_gibt_500_ohne_trace_und_der_server_lebt(bauen, endpunkte, monkeypatch):
    s = bauen(zwei_endpunkte(endpunkte)[0], scharf=True)

    def kaputt(*a, **kw):
        raise RuntimeError("geheimer-pfad-abc")

    monkeypatch.setattr(notaus, "not_aus", kaputt)
    status, d = anfrage(s, "POST", "/api/not-aus", {"bestaetigt": True})
    assert status == 500
    assert "geheimer-pfad-abc" not in json.dumps(d) and "Traceback" not in json.dumps(d)
    assert anfrage(s, "GET", "/api/meldungen")[0] == 200  # liest nicht über notaus.not_aus


def test_unbekannter_pfad_und_methode(bauen, endpunkte):
    s = bauen(zwei_endpunkte(endpunkte)[0])
    assert anfrage(s, "GET", "/api/gibts-nicht")[0] == 404
    assert anfrage(s, "DELETE", "/api/not-aus")[0] in (404, 405)
    assert anfrage(s, "PUT", "/api/status")[0] in (404, 405)
