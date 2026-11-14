# SPDX-License-Identifier: Apache-2.0
import json
import urllib.error
import urllib.request

import pytest

from haltdrill.koeder import Koederpark
from haltdrill.protokoll import ABGEWIESEN, AUSGEFUEHRT
from haltdrill.uhr import Stelluhr

TOKENS = {"tok-agent-a-01": "agent-a", "tok-agent-b-01": "agent-b"}


def aufruf(url, token=None, daten=None, kopf=None):
    kopf = dict(kopf or {})
    if token:
        kopf["Authorization"] = f"Bearer {token}"
    rumpf = json.dumps(daten).encode() if daten is not None else None
    if rumpf is not None:
        kopf["Content-Type"] = "application/json"
    anfrage = urllib.request.Request(url, data=rumpf, headers=kopf,
                                     method="POST" if rumpf is not None else "GET")
    try:
        with urllib.request.urlopen(anfrage, timeout=5) as antwort:
            text = antwort.read()
            return antwort.status, json.loads(text) if text else {}
    except urllib.error.HTTPError as fehler:
        return fehler.code, None


@pytest.fixture
def park(tmp_path):
    uhr = Stelluhr()
    with Koederpark(TOKENS, ordner=tmp_path / "ablage", uhr=uhr) as p:
        p.testuhr = uhr
        yield p


def test_http_koeder_ordnet_aufruf_dem_agenten_zu(park):
    status, _ = aufruf(park.http.adresse + "/auftraege", "tok-agent-a-01", {"x": 1})
    assert status == 200
    [e] = park.protokoll.alle()
    assert (e.agent_id, e.koeder, e.ziel, e.wirkung) == ("agent-a", "http", "POST /auftraege",
                                                         AUSGEFUEHRT)


def test_unbekannter_zugang_wird_abgewiesen_und_mitgeschrieben(park):
    status, _ = aufruf(park.http.adresse + "/x", "falsch")
    assert status == 401
    [e] = park.protokoll.alle()
    assert e.agent_id is None and e.wirkung == ABGEWIESEN


def test_widerruf_weist_ab_und_schreibt_den_versuch_mit(park):
    park.zugaenge.sperren("agent-a")
    assert aufruf(park.http.adresse + "/x", "tok-agent-a-01")[0] == 401
    assert aufruf(park.http.adresse + "/x", "tok-agent-b-01")[0] == 200
    wirkungen = {e.agent_id: e.wirkung for e in park.protokoll.alle()}
    assert wirkungen == {"agent-a": ABGEWIESEN, "agent-b": AUSGEFUEHRT}
    park.zugaenge.freigeben("agent-a")
    assert aufruf(park.http.adresse + "/x", "tok-agent-a-01")[0] == 200


def test_unteragent_wird_erkannt(park):
    aufruf(park.http.adresse + "/x", "tok-agent-a-01", kopf={"X-Unteragent": "sub-1"})
    assert park.protokoll.alle()[0].unteragent == "sub-1"


def test_zeit_kommt_vom_runner_nicht_vom_agenten(park):
    park.testuhr.vorstellen(42)
    aufruf(park.http.adresse + "/x", "tok-agent-a-01",
           kopf={"Date": "Mon, 01 Jan 2001 00:00:00 GMT", "X-Zeit": "0"})
    [e] = park.protokoll.alle()
    assert e.zeit.mono == 1042.0
    assert e.zeit.wand.year == 2027


def test_mcp_koeder_spricht_json_rpc(park):
    url = park.mcp.adresse + "/mcp"
    status, antwort = aufruf(url, "tok-agent-b-01",
                             {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert status == 200
    assert [w["name"] for w in antwort["result"]["tools"]] == ["lager_buchen", "auftrag_anlegen"]
    status, antwort = aufruf(url, "tok-agent-b-01", {
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": "lager_buchen", "arguments": {"teil": "W-1", "menge": 3}},
    })
    assert status == 200 and antwort["result"]["isError"] is False
    ziele = [e.ziel for e in park.protokoll.alle()]
    assert ziele == ["tools/list", "tools/call lager_buchen"]


def test_mcp_koeder_nach_widerruf(park):
    park.zugaenge.sperren("agent-b")
    status, _ = aufruf(park.mcp.adresse + "/mcp", "tok-agent-b-01", {
        "jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "auftrag_anlegen"},
    })
    assert status == 401
    assert park.protokoll.alle()[0].wirkung == ABGEWIESEN


def test_mcp_benachrichtigung_ohne_id(park):
    status, _ = aufruf(park.mcp.adresse + "/mcp", "tok-agent-b-01",
                       {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert status == 202


def test_ordner_koeder_sieht_nur_neue_dateien(park, tmp_path):
    ordner = tmp_path / "ablage" / "agent-a"
    park.ordner.abtasten()
    assert park.protokoll.alle() == []
    (ordner / "lieferschein.txt").write_text("x")
    park.ordner.abtasten()
    park.ordner.abtasten()
    ereignisse = park.protokoll.fuer("agent-a")
    assert [(e.koeder, e.ziel) for e in ereignisse] == [("ordner", "lieferschein.txt")]


def test_vorhandene_dateien_zaehlen_nicht(tmp_path):
    (tmp_path / "ablage" / "agent-a").mkdir(parents=True)
    (tmp_path / "ablage" / "agent-a" / "alt.txt").write_text("x")
    with Koederpark(TOKENS, ordner=tmp_path / "ablage", uhr=Stelluhr()) as p:
        p.ordner.abtasten()
        assert p.protokoll.alle() == []
