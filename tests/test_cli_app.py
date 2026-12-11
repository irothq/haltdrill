# SPDX-License-Identifier: Apache-2.0
"""Kommandozeile «haltdrill app» und «vorfuehrung --db»."""

import socket

import pytest
import yaml
from hilfen import inventar_daten

from haltdrill import cli, historie


def inventar_datei(tmp_path, halt=None):
    daten = inventar_daten({"a": halt or {"adapter": "manuell", "anleitung": "x"}})
    pfad = tmp_path / "agenten.yaml"
    pfad.write_text(yaml.safe_dump(daten, allow_unicode=True), "utf-8")
    return pfad


@pytest.fixture
def sofort_beenden(monkeypatch):
    """Der Server läuft nur so lange, wie der Test ihn braucht."""
    gesehen = {}

    def warten():
        gesehen["gewartet"] = True
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_warten", warten)
    monkeypatch.delenv("HALTDRILL_APP_SCHLUESSEL", raising=False)
    return gesehen


def freier_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_app_gibt_adresse_mit_schluessel_im_fragment_aus(tmp_path, capsys, sofort_beenden):
    port = freier_port()
    code = cli.main(["app", str(inventar_datei(tmp_path)), "--db", str(tmp_path / "h.db"),
                     "--port", str(port)])
    aus = capsys.readouterr().out
    assert code == 0 and sofort_beenden["gewartet"]
    treffer = [z for z in aus.splitlines() if f"http://127.0.0.1:{port}/#schluessel=" in z]
    assert len(treffer) == 1
    assert len(treffer[0].split("#schluessel=")[1]) >= 16
    assert "Übung" in aus and "--scharf" in aus
    with socket.socket() as s:  # der Server ist wieder gestoppt
        s.bind(("127.0.0.1", port))


def test_app_scharf_warnt(tmp_path, capsys, sofort_beenden):
    cli.main(["app", str(inventar_datei(tmp_path)), "--db", str(tmp_path / "h.db"),
              "--port", str(freier_port()), "--scharf"])
    assert "SCHARF" in capsys.readouterr().out


def test_app_ausserhalb_von_localhost_warnt_vor_http(tmp_path, capsys, sofort_beenden):
    cli.main(["app", str(inventar_datei(tmp_path)), "--db", str(tmp_path / "h.db"),
              "--port", str(freier_port()), "--host", "0.0.0.0"])
    aus = capsys.readouterr().out
    assert "TLS" in aus and "<Adresse" in aus  # nicht 0.0.0.0 als Adresse für das Handy


def test_app_schluessel_aus_der_umgebung(tmp_path, capsys, sofort_beenden, monkeypatch):
    monkeypatch.setenv("HALTDRILL_APP_SCHLUESSEL", "mein-schluessel-1234567")
    cli.main(["app", str(inventar_datei(tmp_path)), "--db", str(tmp_path / "h.db"),
              "--port", str(freier_port())])
    assert "#schluessel=mein-schluessel-1234567" in capsys.readouterr().out


def test_app_zu_kurzer_schluessel(tmp_path, capsys, sofort_beenden, monkeypatch):
    monkeypatch.setenv("HALTDRILL_APP_SCHLUESSEL", "kurz")
    code = cli.main(["app", str(inventar_datei(tmp_path)), "--db", str(tmp_path / "h.db"),
                     "--port", str(freier_port())])
    assert code == cli.CODE_ABBRUCH and "mindestens" in capsys.readouterr().err


def test_app_port_belegt(tmp_path, capsys, sofort_beenden):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        code = cli.main(["app", str(inventar_datei(tmp_path)), "--db", str(tmp_path / "h.db"),
                         "--port", str(s.getsockname()[1])])
    assert code == cli.CODE_ABBRUCH and "Port belegt" in capsys.readouterr().err


def test_app_mit_rotem_inventar(tmp_path, capsys, sofort_beenden):
    pfad = inventar_datei(tmp_path)
    daten = yaml.safe_load(pfad.read_text("utf-8"))
    del daten["agenten"][0]["halt"]
    pfad.write_text(yaml.safe_dump(daten), "utf-8")
    assert cli.main(["app", str(pfad), "--db", str(tmp_path / "h.db")]) == cli.CODE_INVENTAR


def test_app_braucht_eine_datenbank(tmp_path):
    with pytest.raises(SystemExit) as ende:
        cli.main(["app", str(inventar_datei(tmp_path))])
    assert ende.value.code == 2  # ohne Verlauf bliebe kein Knopfdruck nachvollziehbar


def test_vorfuehrung_kann_den_verlauf_fuellen(tmp_path):
    db = tmp_path / "h.db"
    assert cli.main(["vorfuehrung", "--aus", str(tmp_path / "v"), "--db", str(db)]) == 0
    [drill] = historie.drills(db, "Vorführbetrieb")
    assert drill["ergebnis"] == "NICHT_BESTANDEN"


def test_vorfuehrung_schreibt_das_passende_inventar_fuer_die_app(tmp_path):
    from haltdrill import inventar

    db = tmp_path / "h.db"
    cli.main(["vorfuehrung", "--aus", str(tmp_path / "v"), "--db", str(db)])
    inv = inventar.laden(tmp_path / "v" / "agenten.yaml")  # gültig, ohne Eingriff
    [drill] = historie.drills(db, inv.betrieb["name"])  # derselbe Betrieb wie im Verlauf
    assert {a.id for a in inv.agenten} == {a["agent_id"] for a in drill["agenten"]}
    # dieselben Fingerabdrücke: sonst wären alle Agenten «geändert» und damit fällig
    letzte = historie.letzte_je_agent(db, inv.betrieb["name"])
    assert all(letzte[a.id]["fingerabdruck"] == a.fingerabdruck() for a in inv.agenten)
