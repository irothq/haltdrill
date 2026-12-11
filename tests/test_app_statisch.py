# SPDX-License-Identifier: Apache-2.0
"""Die Handy-App als Dateien: vollständig, ohne Fremdserver, ohne gefährliche Muster."""

import http.client
import json
import re
import shutil
import struct
import subprocess
from pathlib import Path

import pytest
from hilfen import inventar_daten
from test_appserver import SCHLUESSEL, anfrage

from haltdrill import appserver, inventar
from haltdrill.appserver import AppServer

APP = Path(appserver.__file__).parent / "app"


@pytest.fixture
def server():
    inv = inventar.aus_daten(inventar_daten({"a": {"adapter": "manuell", "anleitung": "x"}}))
    with AppServer(inv, None, SCHLUESSEL) as s:
        yield s


def test_jede_datei_der_app_wird_ausgeliefert_und_jede_route_hat_eine_datei():
    dateien = {p.name for p in APP.iterdir()}
    geliefert = {name for name, _ in appserver._STATISCH.values()}
    assert dateien == geliefert  # keine Waise, keine fehlende Datei


def test_statische_dateien_ohne_schluessel_mit_sicherheitskoepfen(server):
    for pfad, (name, typ) in appserver._STATISCH.items():
        verbindung = http.client.HTTPConnection(server.host, server.port, timeout=5)
        verbindung.request("GET", pfad)
        antwort = verbindung.getresponse()
        inhalt = antwort.read()
        verbindung.close()
        assert antwort.status == 200, pfad
        assert inhalt == (APP / name).read_bytes(), pfad
        assert antwort.getheader("Content-Type") == typ
        assert "default-src 'self'" in antwort.getheader("Content-Security-Policy")
        assert antwort.getheader("X-Content-Type-Options") == "nosniff"
        assert antwort.getheader("Cache-Control") == "no-cache"


@pytest.mark.parametrize("pfad", ["/../pyproject.toml", "/%2e%2e/pyproject.toml", "/app.js/..",
                                  "/app/app.js", "/icon-1.png", "//etc/passwd", "/index.html"])
def test_nichts_ausserhalb_der_liste(server, pfad):
    assert anfrage(server, "GET", pfad, schluessel=None)[0] == 404


def png_groesse(daten: bytes) -> tuple[int, int]:
    assert daten[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", daten[16:24])


def test_manifest_und_symbole_stimmen_ueberein(server):
    manifest = json.loads((APP / "manifest.webmanifest").read_text("utf-8"))
    assert manifest["name"] == "irot Haltdrill" and manifest["display"] == "standalone"
    assert manifest["start_url"] == "/" and manifest["scope"] == "/"
    for symbol in manifest["icons"]:
        status, _ = anfrage(server, "GET", symbol["src"], schluessel=None)
        assert status == 200, symbol["src"]
        if symbol["type"] == "image/png":
            breite, hoehe = png_groesse((APP / symbol["src"].lstrip("/")).read_bytes())
            assert f"{breite}x{hoehe}" == symbol["sizes"]
    assert {s["sizes"] for s in manifest["icons"]} >= {"192x192", "512x512"}  # Android-Installation
    assert png_groesse((APP / "icon-180.png").read_bytes()) == (180, 180)  # iOS


def test_index_verweist_nur_auf_ausgelieferte_dateien(server):
    html = (APP / "index.html").read_text("utf-8")
    assert 'name="viewport"' in html and 'rel="manifest"' in html
    for verweis in re.findall(r'(?:href|src)="(/[^"]*)"', html):
        assert verweis in appserver._STATISCH, verweis


def test_kein_fremdserver_in_den_dateien():
    for datei in APP.iterdir():
        if datei.suffix == ".png":
            continue
        text = datei.read_text("utf-8")
        for url in re.findall(r"https?://[^\s\"')]+", text):
            assert url == "http://www.w3.org/2000/svg", (datei.name, url)


def test_app_js_ohne_gefaehrliche_muster():
    js = (APP / "app.js").read_text("utf-8")
    for muster in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(",
                   "new Function", "setTimeout(\"", "XMLHttpRequest"):
        assert muster not in js, muster
    assert "Bearer" in js and "localStorage" in js


def test_service_worker_fasst_die_api_nie_an():
    sw = (APP / "sw.js").read_text("utf-8")
    assert 'startsWith("/api/")' in sw
    # die Prüfung steht vor jedem Zwischenspeichern
    assert sw.index('startsWith("/api/")') < sw.index("e.respondWith")


@pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")
@pytest.mark.parametrize("name", ["app.js", "sw.js"])
def test_javascript_ist_syntaktisch_gueltig(name):
    lauf = subprocess.run(["node", "--check", str(APP / name)], capture_output=True, text=True)
    assert lauf.returncode == 0, lauf.stderr


def test_texte_in_beiden_sprachen_gleich_vollstaendig():
    js = (APP / "app.js").read_text("utf-8")
    texte = js.split("const TEXTE = {")[1].split("\n};")[0]
    de, en = texte.split("\n  en: {")
    schluessel = {"de": set(re.findall(r'\b([A-Za-z_]\w*): "', de)),
                  "en": set(re.findall(r'\b([A-Za-z_]\w*): "', en))}
    assert len(schluessel["de"]) > 40
    assert schluessel["de"] == schluessel["en"], schluessel["de"] ^ schluessel["en"]
    benutzt = set(re.findall(r'\bt\("(\w+)"\)', js))
    assert benutzt <= schluessel["de"], benutzt - schluessel["de"]
