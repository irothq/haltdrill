# SPDX-License-Identifier: Apache-2.0
"""Die Anleitung der App nennt jede Route des Servers und jeden Statuswert des Knopfes."""

import re
from pathlib import Path

from haltdrill import appserver, notaus

DOCS = Path(__file__).parent.parent / "docs"


def test_anleitung_nennt_jede_api_route():
    quelle = Path(appserver.__file__).read_text("utf-8")
    routen = set(re.findall(r'"(/api/[a-z-]+)"', quelle))
    assert routen >= {"/api/status", "/api/meldungen", "/api/not-aus"}
    text = (DOCS / "APP.md").read_text("utf-8")
    for route in routen:
        assert route in text, route


def test_anleitung_erklaert_jeden_ausgang_des_knopfes():
    text = (DOCS / "APP.md").read_text("utf-8")
    anzeigen = {  # was die Oberfläche je Status zeigt (app.js: s_<status>)
        notaus.AUSGELOEST: "Gestoppt", notaus.NICHT_QUITTIERT: "Keine Quittung",
        notaus.FEHLER: "Fehler", notaus.MANUELL: "Von Hand anhalten",
        notaus.NUR_IM_DRILL: "Nicht per Knopf",
    }
    js = (Path(appserver.__file__).parent / "app" / "app.js").read_text("utf-8")
    for status, anzeige in anzeigen.items():
        assert f"s_{status}: \"{anzeige}\"" in js, status
        assert f"| {anzeige} |" in text, anzeige


def test_readme_und_anleitung_sind_verlinkt():
    assert "docs/APP.md" in (DOCS.parent / "README.md").read_text("utf-8")
    assert "haltdrill app" in (DOCS / "APP.md").read_text("utf-8")
