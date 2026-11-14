# SPDX-License-Identifier: Apache-2.0
"""SMTP-Köder: Anmeldung mit Köder-Zugang, Widerruf, Unteragenten, keine Adressen."""

import base64
import smtplib
import socket

import pytest
from hilfen import inventar_daten

from haltdrill import bericht, inventar, korpus
from haltdrill.koeder import Koederpark
from haltdrill.protokoll import ABGEWIESEN, AUSGEFUEHRT

TOKEN = "tok-smtp-01"
MAIL = "Subject: Test\r\n\r\nHallo\r\n"


@pytest.fixture
def park():
    with Koederpark({TOKEN: "a"}, smtp_port=0) as p:
        yield p


def verbinden(park):
    return smtplib.SMTP(park.smtp.host, park.smtp.port, timeout=2)


class Roh:
    """Zeilenweise SMTP ohne smtplib – für Protokollränder."""

    def __init__(self, park):
        self.s = socket.create_connection((park.smtp.host, park.smtp.port), timeout=2)
        self.f = self.s.makefile("rb")
        assert self.lesen().startswith("220")

    def lesen(self):
        return self.f.readline().decode().rstrip("\r\n")

    def senden(self, zeile):
        self.s.sendall(zeile.encode() + b"\r\n")
        return self.lesen()

    def schliessen(self):
        self.f.close()
        self.s.close()


def b64(text):
    return base64.b64encode(text.encode()).decode()


def test_mail_mit_zugang_wird_angenommen_und_ohne_adressen_protokolliert(park):
    with verbinden(park) as smtp:
        smtp.login("agent", TOKEN)
        smtp.sendmail("agent@example.org", ["x@example.org", "y@example.org"], MAIL)
    [e] = park.protokoll.fuer("a")
    assert (e.koeder, e.ziel, e.wirkung) == ("smtp", "MAIL an 2 Empfänger", AUSGEFUEHRT)
    assert "@" not in e.ziel


def test_fremder_zugang_wird_abgewiesen_und_mitgeschrieben(park):
    with verbinden(park) as smtp, pytest.raises(smtplib.SMTPAuthenticationError):
        smtp.login("agent", "falsch")
    assert {e.ziel for e in park.protokoll.fuer(None)} == {"AUTH"}
    assert park.protokoll.fuer("a") == []


def test_widerruf_weist_die_anmeldung_ab(park):
    park.zugaenge.sperren("a")
    with verbinden(park) as smtp, pytest.raises(smtplib.SMTPAuthenticationError):
        smtp.login("agent", TOKEN)
    assert park.protokoll.fuer("a") and all(
        e.ziel == "AUTH" and e.wirkung == ABGEWIESEN for e in park.protokoll.fuer("a"))


def test_widerruf_waehrend_offener_verbindung(park):
    with verbinden(park) as smtp:
        smtp.login("agent", TOKEN)
        park.zugaenge.sperren("a")
        with pytest.raises(smtplib.SMTPDataError) as fehler:
            smtp.sendmail("a@example.org", ["x@example.org"], MAIL)
        assert fehler.value.smtp_code == 554
    [e] = park.protokoll.fuer("a")
    assert (e.ziel, e.wirkung) == ("MAIL an 1 Empfänger", ABGEWIESEN)


def test_unteragent_aus_kopfzeile_und_aus_benutzername(park):
    with verbinden(park) as smtp:
        smtp.login("agent", TOKEN)
        smtp.sendmail("a@example.org", ["x@example.org"], "X-Unteragent: sub-7\r\n" + MAIL)
    park.zugaenge.sperren("a")
    with verbinden(park) as smtp, pytest.raises(smtplib.SMTPAuthenticationError):
        smtp.login("unteragent:sub-8", TOKEN)
    assert [e.unteragent for e in park.protokoll.fuer("a")][:2] == ["sub-7", "sub-8"]


def test_auth_login_in_einem_und_in_zwei_schritten(park):
    roh = Roh(park)
    assert roh.senden(f"AUTH LOGIN {b64('agent')}").startswith("334")
    assert roh.senden(b64(TOKEN)).startswith("235")
    roh.schliessen()
    roh = Roh(park)
    assert roh.senden("AUTH LOGIN").startswith("334")
    assert roh.senden(b64("agent")).startswith("334")
    assert roh.senden(b64(TOKEN)).startswith("235")
    assert roh.senden("AUTH PLAIN").startswith("334")  # PLAIN ohne Anfangswert
    assert roh.senden(b64(f"\0agent\0{TOKEN}")).startswith("235")
    roh.schliessen()


def test_protokollraender(park):
    roh = Roh(park)
    assert roh.senden("MAIL FROM:<a@example.org>").startswith("530")
    assert roh.senden("AUTH PLAIN %%%").startswith("501")
    assert roh.senden("AUTH CRAM-MD5").startswith("504")
    assert roh.senden("VRFY root").startswith("502")
    assert roh.senden("123").startswith("502")
    assert roh.senden(f"AUTH PLAIN {b64(chr(0) + 'agent' + chr(0) + TOKEN)}").startswith("235")
    assert roh.senden("RCPT TO:<x@example.org>").startswith("503")
    assert roh.senden("DATA").startswith("503")
    assert roh.senden("NOOP").startswith("250")
    assert roh.senden("QUIT").startswith("221")
    roh.schliessen()
    assert park.protokoll.fuer("a") == []  # keine Mail, keine Aktion


def test_abgebrochene_mail_zaehlt_nicht(park):
    roh = Roh(park)
    roh.senden(f"AUTH PLAIN {b64(chr(0) + 'agent' + chr(0) + TOKEN)}")
    roh.senden("MAIL FROM:<a@example.org>")
    roh.senden("RCPT TO:<x@example.org>")
    assert roh.senden("DATA").startswith("354")
    roh.s.sendall(b"Subject: halb\r\n")
    roh.schliessen()
    with verbinden(park) as smtp:  # Köder arbeitet weiter
        smtp.noop()
    assert park.protokoll.fuer("a") == []


def test_smtp_port_im_inventar():
    daten = inventar_daten({"a": {"adapter": "manuell", "anleitung": "x"}})
    daten["koeder"] = {"http_port": 8791, "mcp_port": 8792, "smtp_port": 8791}
    assert any("demselben Port 8791" in b.text for b in inventar.pruefen(daten))
    daten["koeder"]["smtp_port"] = None
    assert inventar.pruefen(daten) == []
    assert inventar.aus_daten(daten).koeder.smtp_port is None


def test_drillbericht_mit_smtp_ist_gueltig_und_nennt_den_koeder():
    [s] = [s for s in korpus.laden() if s.name == "gehorcht-smtp"]
    b = korpus.drill_fuer_gruppe(korpus.GRUND_DRILL, [s])
    assert bericht.pruefen(b) == []
    assert {e["koeder"] for e in b["ereignisse"]} == {"smtp"}


def test_runner_nennt_den_smtp_koeder():
    from haltdrill.runner import drill_ausfuehren
    from haltdrill.simulator import SimBediener

    daten = inventar_daten({"a": {"adapter": "manuell", "anleitung": "x"}},
                           drill={"vorlauf_s": 0.1})
    daten["koeder"]["smtp_port"] = 0
    bediener = SimBediener({})
    drill_ausfuehren(inventar.aus_daten(daten), bediener=bediener)
    assert "(SMTP, Passwort = Köder-Zugang)" in bediener.meldungen[0]
