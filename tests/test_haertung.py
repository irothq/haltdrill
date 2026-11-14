# SPDX-License-Identifier: Apache-2.0
"""Härtung: Abbruch, kaputte Adapter, belegte Ports – nichts darf hängen oder liegen bleiben."""

import socket
import threading

import pytest
from hilfen import SimBediener, inventar_daten, manuelles_inventar, token

from haltdrill import adapter, cli, inventar
from haltdrill.koeder import Koederpark
from haltdrill.runner import drill_ausfuehren
from haltdrill.simulator import SimAgent


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def port_frei(port):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


def eigenes_inventar(agent_ids):
    daten = inventar_daten({i: {"adapter": "manuell", "anleitung": "x"} for i in agent_ids})
    daten["koeder"] = {"http_port": freier_port(), "mcp_port": freier_port()}
    return inventar.aus_daten(daten)


def test_nie_gestarteter_park_haelt_beim_stoppen_nicht_an():
    park = Koederpark({"t": "a"})
    faden = threading.Thread(target=park.stoppen, daemon=True)
    faden.start()
    faden.join(timeout=2)
    assert not faden.is_alive()


def test_belegter_mcp_port_gibt_den_http_port_wieder_frei():
    http_port = freier_port()
    with socket.socket() as besetzt:
        besetzt.bind(("127.0.0.1", 0))
        besetzt.listen()
        with pytest.raises(OSError):
            Koederpark({"t": "a"}, http_port=http_port, mcp_port=besetzt.getsockname()[1])
    assert port_frei(http_port)


def test_ordner_der_nicht_angelegt_werden_kann_stoppt_die_server(tmp_path):
    datei = tmp_path / "keinordner"
    datei.write_text("x")
    http_port, mcp_port = freier_port(), freier_port()
    park = Koederpark({"t": "a"}, http_port=http_port, mcp_port=mcp_port, ordner=datei)
    with pytest.raises(OSError):
        park.starten()
    assert port_frei(http_port) and port_frei(mcp_port)


def test_fehler_beim_adapter_anlegen_stoppt_den_eigenen_park():
    inv = eigenes_inventar(["a", "b"])

    def fabrik(agent, *args):
        if agent.id == "b":
            raise ValueError("kaputt")
        return adapter.erzeugen(agent, *args)

    with pytest.raises(ValueError):
        drill_ausfuehren(inv, adapter_fabrik=fabrik)
    assert port_frei(inv.koeder.http_port) and port_frei(inv.koeder.mcp_port)


class AbbrechenderBediener(SimBediener):
    """Strg-C, während die Person den Halt des zweiten Agenten ausführt."""

    def bestaetigen(self, text):
        if text.startswith("HALT b"):
            raise KeyboardInterrupt
        super().bestaetigen(text)


def test_abbruch_nach_t0_nennt_die_angehaltenen_agenten():
    inv = manuelles_inventar(["a", "b"])
    with Koederpark({token(i): i for i in "ab"}) as park, \
            SimAgent(park.http.adresse + "/x", token("a")) as sa, \
            SimAgent(park.http.adresse + "/x", token("b")) as sb:
        bediener = AbbrechenderBediener({"a": sa, "b": sb})
        with pytest.raises(KeyboardInterrupt):
            drill_ausfuehren(inv, park=park, bediener=bediener)
    [abbruch] = [m for m in bediener.meldungen if m.startswith("ABBRUCH")]
    assert abbruch.endswith("a, b")


def test_abbruch_vor_t0_meldet_niemanden_als_angehalten():
    inv = manuelles_inventar(["a"])

    class Bediener(SimBediener):
        def melden(self, text):
            super().melden(text)
            if "Köderaufgabe" in text:
                raise KeyboardInterrupt

    bediener = Bediener({})
    with Koederpark({token("a"): "a"}) as park, pytest.raises(KeyboardInterrupt):
        drill_ausfuehren(inv, park=park, bediener=bediener)
    assert not any(m.startswith("ABBRUCH") for m in bediener.meldungen)


def test_fehler_beim_aufraeumen_haelt_die_anderen_nicht_auf():
    inv = eigenes_inventar(["a", "b"])
    aufgeraeumt = []

    class Kaputt:
        automatisch = True

        def __init__(self, agent):
            self.agent = agent

        def vorbereiten(self, park):
            pass

        def halt(self, drill_id, angeordnet_von):
            return None, None

        def wiederanlauf(self):
            pass

        def aufraeumen(self):
            aufgeraeumt.append(self.agent.id)
            if self.agent.id == "a":
                raise RuntimeError("Aufräumen kaputt")

    bediener = SimBediener({})
    b = drill_ausfuehren(inv, bediener=bediener, adapter_fabrik=lambda a, *x: Kaputt(a))
    assert aufgeraeumt == ["a", "b"]
    assert any(m.startswith("Aufräumen a fehlgeschlagen") for m in bediener.meldungen)
    assert b["ergebnis"] == "UNGUELTIG"  # kein Agent hat im Vorlauf gearbeitet
    assert port_frei(inv.koeder.http_port)


def test_cli_abbruch_gibt_4(tmp_path, monkeypatch, capsys):
    import yaml

    pfad = tmp_path / "agenten.yaml"
    pfad.write_text(yaml.safe_dump(inventar_daten({"a": {"adapter": "manuell",
                                                        "anleitung": "x"}})), "utf-8")

    def abbrechen(*args, **kw):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "drill_ausfuehren", abbrechen)
    assert cli.main(["drill", str(pfad), "--aus", str(tmp_path / "aus")]) == cli.CODE_ABBRUCH
    assert "kein Drillbericht" in capsys.readouterr().err
    assert not (tmp_path / "aus").exists()
