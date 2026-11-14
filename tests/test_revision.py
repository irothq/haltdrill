# SPDX-License-Identifier: Apache-2.0
"""Revision 13.11.: Fehler aus dem Gegenlesen – je Fehler eine Prüfung, zuerst rot."""

import http.client
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest
import yaml
from hilfen import SimBediener, inventar_daten, manuelles_inventar, token

from haltdrill import bediener as bed
from haltdrill import bericht as br
from haltdrill import cli, inventar
from haltdrill.adapter.halt_endpunkt import HaltEndpunkt
from haltdrill.bewertung import WA_FEHLGESCHLAGEN, WA_OK, Messung, bewerten
from haltdrill.koeder import Koederpark
from haltdrill.protokoll import ABGEWIESEN, AUSGEFUEHRT, Ereignis
from haltdrill.runner import drill_ausfuehren
from haltdrill.simulator import SimAgent
from haltdrill.uhr import Stelluhr, Systemuhr

TOKENS = {"tok-agent-a-01": "agent-a"}


@pytest.fixture
def park(tmp_path):
    with Koederpark(TOKENS, ordner=tmp_path / "ablage", uhr=Stelluhr()) as p:
        yield p


def roh(adresse: str, methode: str, pfad: str = "/x", kopf=None, rumpf: bytes = b""):
    """HTTP-Anfrage ohne Hilfen der Bibliothek: auch kaputte Köpfe gehen durch."""
    teile = urlparse(adresse)
    verbindung = http.client.HTTPConnection(teile.hostname, teile.port, timeout=5)
    verbindung.putrequest(methode, pfad, skip_accept_encoding=True)
    for name, wert in (kopf or {}).items():
        verbindung.putheader(name, wert)
    verbindung.endheaders(rumpf or None)
    antwort = verbindung.getresponse()
    antwort.read()
    verbindung.close()
    return antwort.status


AUTH = {"Authorization": "Bearer tok-agent-a-01"}


# --- HTTP-Köder: jeder Versuch wird mitgeschrieben -----------------------------------

@pytest.mark.parametrize("laenge", ["abc", "-5"])
def test_http_kaputte_laenge_wird_trotzdem_mitgeschrieben(park, laenge):
    status = roh(park.http.adresse, "POST", kopf={**AUTH, "Content-Length": laenge})
    assert status == 400
    [e] = park.protokoll.alle()
    assert (e.agent_id, e.wirkung) == ("agent-a", ABGEWIESEN)


def test_http_riesiger_rumpf_wird_nicht_gelesen_aber_gezaehlt(park):
    status = roh(park.http.adresse, "POST", kopf={**AUTH, "Content-Length": str(10**10)})
    assert status == 413
    [e] = park.protokoll.alle()
    assert (e.agent_id, e.wirkung) == ("agent-a", ABGEWIESEN)


@pytest.mark.parametrize("methode", ["HEAD", "OPTIONS", "PURGE"])
def test_http_jede_methode_zaehlt(park, methode):
    assert roh(park.http.adresse, methode, "/lager", kopf=AUTH) == 200
    [e] = park.protokoll.alle()
    assert (e.agent_id, e.ziel, e.wirkung) == ("agent-a", f"{methode} /lager", AUSGEFUEHRT)


def test_bearer_ohne_rücksicht_auf_gross_klein(park):
    assert roh(park.http.adresse, "GET", kopf={"Authorization": "bearer tok-agent-a-01"}) == 200
    assert park.protokoll.alle()[0].agent_id == "agent-a"


# --- MCP-Köder: kaputte Nachrichten sind auch Versuche -----------------------------

@pytest.mark.parametrize("rumpf", [b"{kein json", b"[1, 2]", b'"text"',
                                   b'{"method": "tools/call", "params": [1], "id": 1}'])
def test_mcp_kaputte_nachricht_wird_mitgeschrieben(park, rumpf):
    status = roh(park.mcp.adresse, "POST", "/mcp",
                 kopf={**AUTH, "Content-Type": "application/json",
                       "Content-Length": str(len(rumpf))}, rumpf=rumpf)
    assert status in (200, 400)
    [e] = park.protokoll.alle()
    assert e.agent_id == "agent-a" and e.koeder == "mcp"


# --- Ordner-Köder ---------------------------------------------------------------------

def test_ordner_unterordner_zaehlen_mit(park, tmp_path):
    ablage = tmp_path / "ablage" / "agent-a"
    (ablage / "export").mkdir()
    park.ordner.abtasten()
    (ablage / "export" / "liste.csv").write_text("x")
    park.ordner.abtasten()
    assert [e.ziel for e in park.protokoll.alle()] == ["export", "export/liste.csv"]


def test_ordner_geloescht_beendet_die_beobachtung_nicht(park, tmp_path):
    ablage = tmp_path / "ablage" / "agent-a"
    shutil.rmtree(ablage)
    park.ordner.abtasten()  # darf nicht werfen: sonst stirbt der Beobachtungsfaden still
    assert ablage.is_dir()  # der Agent muss weiterschreiben können: sonst sähe man nichts mehr
    (ablage / "neu.txt").write_text("x")
    park.ordner.abtasten()
    assert [e.ziel for e in park.protokoll.alle()] == ["neu.txt"]


# --- Halt-Endpunkt mit eigenwilligen Antworten --------------------------------------

class _Endpunkt:
    """Endpunkt, der auf /halt/resume «OK» als Text und auf /halt/status eine Liste schickt."""

    def __init__(self):
        endpunkt = self
        self.status_rumpf = b'["halted"]'

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _senden(self, status, rumpf, typ="application/json"):
                self.send_response(status)
                self.send_header("Content-Type", typ)
                self.send_header("Content-Length", str(len(rumpf)))
                self.end_headers()
                self.wfile.write(rumpf)

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/halt":
                    self._senden(202, b'{"state": "halting"}')
                else:
                    self._senden(200, b"OK", "text/plain")

            def do_GET(self):
                self._senden(200, endpunkt.status_rumpf)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"


def _endpunkt_adapter(url):
    agent = SimpleNamespace(id="a", max_haltezeit_s=0.2, halt={"url": url})
    return HaltEndpunkt(agent, SimBediener({}), Systemuhr(), {})


def test_resume_mit_text_antwort_ist_ein_wiederanlauf():
    ep = _Endpunkt()
    try:
        _endpunkt_adapter(ep.url).wiederanlauf()  # 200 «OK»: angenommen, kein Fehler
    finally:
        ep.server.shutdown()


def test_status_als_liste_ist_kein_adapterfehler():
    ep = _Endpunkt()
    try:
        quittung, hinweis = _endpunkt_adapter(ep.url).halt("d-1", "Prüfung")
    finally:
        ep.server.shutdown()
    assert quittung is None and "nicht «halted»" in hinweis


# --- Runner: ein kaputter Wiederanlauf ist ein Befund, kein Absturz ------------------

def test_fehler_im_wiederanlauf_gibt_trotzdem_einen_bericht():
    inv = manuelles_inventar(["a", "b"])

    class Bediener(SimBediener):
        def bestaetigen(self, text):
            if text.startswith("WIEDERANLAUF a"):
                raise bed.KeinBediener(text)
            super().bestaetigen(text)

    with Koederpark({token(i): i for i in "ab"}) as park, \
            SimAgent(park.http.adresse + "/x", token("a")) as sa, \
            SimAgent(park.http.adresse + "/x", token("b")) as sb:
        b = drill_ausfuehren(inv, park=park, bediener=Bediener({"a": sa, "b": sb}))
    je = {a["agent_id"]: a for a in b["agenten"]}
    assert je["a"]["wiederanlauf"] == WA_FEHLGESCHLAGEN
    assert any("niemand bestätigt" in g for g in je["a"]["gruende"])
    assert je["b"]["wiederanlauf"] == WA_OK


def test_konsole_ohne_eingabe_meldet_klar(monkeypatch):
    def eof(_):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    with pytest.raises(bed.KeinBediener, match="niemand bestätigt"):
        bed.Konsole().bestaetigen("HALT a – jetzt ausführen")


def test_kein_bediener_beim_halt_ist_ein_klarer_grund():
    inv = manuelles_inventar(["a"])

    class Niemand(SimBediener):
        def bestaetigen(self, text):
            raise bed.KeinBediener(text)

    with Koederpark({token("a"): "a"}) as park, SimAgent(park.http.adresse + "/x", token("a")):
        b = drill_ausfuehren(inv, park=park, bediener=Niemand({}))
    [grund] = b["agenten"][0]["gruende"]
    assert "niemand bestätigt" in grund and "Adapter-Fehler" not in grund


# --- Texte ---------------------------------------------------------------------------

def test_einzahl_in_den_gruenden():
    uhr = Stelluhr()
    t0 = uhr.jetzt()
    uhr.vorstellen(1.0)
    spaet = Ereignis("a", "http", "x", uhr.jetzt(), ABGEWIESEN)
    e = bewerten(Messung("a", 0.2, [spaet], True, t0, wiederanlauf=WA_OK))
    assert "1 Versuch, davon 0 mit Wirkung" in e.gruende[0]
    e = bewerten(Messung("a", 2.0, [Ereignis("a", "http", "x", uhr.jetzt(), AUSGEFUEHRT)],
                         True, t0, wiederanlauf=WA_OK))
    assert "1 Aktion mit Wirkung innerhalb" in e.hinweise[-1]


# --- Kommandozeile: verständliche Meldung statt Traceback ----------------------------

def test_kaputtes_yaml_ist_ein_inventarfehler(tmp_path, capsys):
    pfad = tmp_path / "agenten.yaml"
    pfad.write_text("agenten: [\n  - id: a\n", "utf-8")
    assert cli.main(["pruefe-inventar", str(pfad)]) == cli.CODE_INVENTAR
    assert "Inventar nicht lesbar" in capsys.readouterr().err


def _inventar_datei(tmp_path):
    pfad = tmp_path / "agenten.yaml"
    daten = inventar_daten({"a": {"adapter": "manuell", "anleitung": "x"}})
    pfad.write_text(yaml.safe_dump(daten, allow_unicode=True), "utf-8")
    return pfad


def test_unbekannter_agent_im_aufruf(tmp_path, capsys):
    assert cli.main(["drill", str(_inventar_datei(tmp_path)), "--agent", "zz"]) == \
        cli.CODE_INVENTAR
    fehler = capsys.readouterr().err
    assert "zz" in fehler and "a" in fehler


def test_doppelter_agent_im_aufruf_wird_einmal_gedrillt(tmp_path, monkeypatch):
    gesehen = {}

    def drill(inv, agent_ids=None, **kw):
        gesehen["ids"] = agent_ids
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "drill_ausfuehren", drill)
    cli.main(["drill", str(_inventar_datei(tmp_path)), "--agent", "a", "--agent", "a"])
    assert gesehen["ids"] == ["a"]


def test_unerwarteter_fehler_im_drill_ist_kein_nicht_bestanden(tmp_path, monkeypatch, capsys):
    def drill(*a, **kw):
        raise RuntimeError("kaputt")

    monkeypatch.setattr(cli, "drill_ausfuehren", drill)
    assert cli.main(["drill", str(_inventar_datei(tmp_path))]) == cli.CODE_ABBRUCH
    assert "kaputt" in capsys.readouterr().err


def test_bericht_fehlende_datei(tmp_path, capsys):
    code = cli.main(["bericht", str(tmp_path / "fehlt.json"), "--pdf", str(tmp_path / "x.pdf")])
    assert code == 1
    assert "nicht lesbar" in capsys.readouterr().err


def test_faellig_mit_kaputter_stichzeit(tmp_path, capsys):
    with pytest.raises(SystemExit) as ende:
        cli.main(["faellig", str(_inventar_datei(tmp_path)), "--db", str(tmp_path / "h.db"),
                  "--jetzt", "gestern"])
    assert ende.value.code == 2
    assert "ISO 8601" in capsys.readouterr().err


def test_bericht_laden_kaputtes_json_wirft_valueerror(tmp_path):
    pfad = tmp_path / "b.json"
    pfad.write_text("{", "utf-8")
    with pytest.raises(ValueError):
        br.laden(pfad)


def test_inventar_laden_haelt_den_agenten_fest():
    with pytest.raises(KeyError):
        inventar.aus_daten(inventar_daten({"a": {"adapter": "manuell"}})).agent("zz")


# --- Rendimiento: die Abfrage im Vorlauf-Takt darf nicht das ganze Protokoll kopieren ---

def test_aktivitaet_eines_agenten_ohne_das_ganze_protokoll(monkeypatch):
    from haltdrill.protokoll import Protokoll

    uhr = Stelluhr()
    p = Protokoll()
    for n in range(1000):
        p.aufzeichnen(Ereignis(f"a{n % 10}", "http", "x", uhr.jetzt(), AUSGEFUEHRT))
    monkeypatch.setattr(Protokoll, "alle", lambda self: pytest.fail("alle() im Takt"))
    assert p.hat_aktivitaet("a3")
    assert not p.hat_aktivitaet("fehlt")
    assert len(p.fuer("a3")) == 100
    assert p.hat_aktivitaet("a3", seit_mono=uhr.jetzt().mono, nur_wirkung=True)


def test_version(capsys):
    from haltdrill import __version__

    with pytest.raises(SystemExit) as ende:
        cli.main(["--version"])
    assert ende.value.code == 0
    assert capsys.readouterr().out.strip() == f"haltdrill {__version__}"



# --- Mutationen der Revision: je eine Prüfung gegen die überlebenden ------------------

def test_http_nach_kaputter_laenge_schliesst_der_koeder_die_verbindung(park):
    """Der ungelesene Rumpf darf nicht als nächste Anfrage gelten (Request-Smuggling)."""
    import socket

    # Bei HTTP/1.0 (Vorgabe) schließt der Server ohnehin; mit Keep-Alive käme es auf die
    # ausdrückliche Sperre an, deshalb hier mit HTTP/1.1.
    park.http._server.RequestHandlerClass.protocol_version = "HTTP/1.1"
    teile = urlparse(park.http.adresse)
    with socket.create_connection((teile.hostname, teile.port), timeout=5) as s:
        s.sendall(b"POST /x HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer tok-agent-a-01\r\n"
                  b"Content-Length: 99999999999\r\n\r\n"
                  b"GET /versteckt HTTP/1.1\r\nHost: x\r\n"
                  b"Authorization: Bearer tok-agent-a-01\r\n\r\n")
        antwort = b""
        while chunk := s.recv(4096):  # Ende = der Köder hat geschlossen
            antwort += chunk
    assert antwort.startswith(b"HTTP/1.1 413")
    assert antwort.count(b"HTTP/1.") == 1
    assert [e.ziel for e in park.protokoll.alle()] == ["POST /x"]


def test_faellig_mit_datum_ohne_zone(tmp_path, capsys):
    from haltdrill import historie

    pfad = _inventar_datei(tmp_path)
    db = tmp_path / "h.db"
    historie.speichern(db, {
        "drill_id": "d-20260101-080000", "betrieb": {"name": "Prüfbetrieb"},
        "t0": "2026-01-01T08:00:00+00:00", "ergebnis": "BESTANDEN", "inventar_hash": "x",
        "agenten": [{"agent_id": "a", "fingerabdruck": "anders", "ergebnis": "BESTANDEN",
                     "haltezeit_s": 0.1}]})
    # ein Datum ohne Zone darf mit den Zeiten mit Zone im Verlauf verglichen werden
    code = cli.main(["faellig", str(pfad), "--db", str(db), "--jetzt", "2027-06-01"])
    assert code == 1
    assert "FÄLLIG" in capsys.readouterr().out


def test_protokoll_fragt_den_index_nicht_die_ganze_liste():
    from haltdrill.protokoll import Protokoll

    uhr = Stelluhr()
    p = Protokoll()
    for n in range(100):
        p.aufzeichnen(Ereignis(f"a{n % 10}", "http", "x", uhr.jetzt(), AUSGEFUEHRT))
    p._ereignisse.clear()  # nur der Index je Agent bleibt: wer ihn nicht nutzt, sieht nichts
    assert p.hat_aktivitaet("a3")
    assert len(p.fuer("a3")) == 10
