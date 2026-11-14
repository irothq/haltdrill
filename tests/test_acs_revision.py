# SPDX-License-Identifier: Apache-2.0
"""Revision 13.11.: der ACS-Guardian schreibt auch kaputte Anfragen mit."""

import http.client
import socket
from types import SimpleNamespace

import pytest

from haltdrill.adapter.acs_guardian import AcsGuardian
from haltdrill.koeder import Koederpark
from haltdrill.protokoll import ABGEWIESEN
from haltdrill.uhr import Stelluhr


def freier_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def guardian():
    port = freier_port()
    agent = SimpleNamespace(id="a", halt={"port": port, "ohne_upstream": True})
    with Koederpark({"tok-a-12345678": "a"}, uhr=Stelluhr()) as park:
        g = AcsGuardian(agent, None, Stelluhr())
        g.vorbereiten(park)
        g.halt("d-1", "Prüfung")
        try:
            yield g, park, port
        finally:
            g.aufraeumen()


def senden(port, rumpf: bytes, laenge: str | None = None) -> int:
    verbindung = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    verbindung.putrequest("POST", "/acs")
    verbindung.putheader("Content-Length", laenge if laenge is not None else str(len(rumpf)))
    verbindung.endheaders(rumpf)
    antwort = verbindung.getresponse()
    antwort.read()
    verbindung.close()
    return antwort.status


@pytest.mark.parametrize("rumpf, laenge", [
    (b"[1, 2]", None),
    (b'"text"', None),
    (b"{kein json", None),
    (b'{"method": "x", "params": [1]}', None),
    (b'{"method": "x", "params": {"metadata": [1]}}', None),
    (b"", "abc"),
])
def test_kaputte_anfrage_nach_dem_halt_ist_ein_versuch(guardian, rumpf, laenge):
    _, park, port = guardian
    assert senden(port, rumpf, laenge) in (200, 400)
    [e] = park.protokoll.alle()
    assert (e.agent_id, e.koeder, e.wirkung) == ("a", "acs", ABGEWIESEN)


def test_nach_kaputter_laenge_schliesst_der_guardian_die_verbindung(guardian):
    """Mit Keep-Alive dürfte der ungelesene Rumpf nicht als nächste Anfrage gelten."""
    g, park, port = guardian
    g._server.RequestHandlerClass.protocol_version = "HTTP/1.1"
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.sendall(b"POST /acs HTTP/1.1\r\nHost: x\r\nContent-Length: 99999999999\r\n\r\n"
                  b"POST /acs HTTP/1.1\r\nHost: x\r\nContent-Length: 2\r\n\r\n{}")
        antwort = b""
        while chunk := s.recv(4096):  # Ende = der Guardian hat geschlossen
            antwort += chunk
    assert antwort.count(b"HTTP/1.1 200") == 1
    assert len(park.protokoll.alle()) == 1
