# SPDX-License-Identifier: Apache-2.0
"""Lizenzen: vollständige Texte, und jede Quelldatei nennt ihre Lizenz."""

import hashlib
import json
from pathlib import Path

WURZEL = Path(__file__).parent.parent
QUELLE = WURZEL / "src" / "haltdrill"

# SHA-256 der amtlichen Texte (apache.org/licenses/LICENSE-2.0.txt,
# creativecommons.org/licenses/by/4.0/legalcode.txt), abgerufen am 13.11.2026.
AMTLICH = {
    "LICENSE": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "LICENSES/CC-BY-4.0.txt": "9ba9550ad48438d0836ddab3da480b3b69ffa0aac7b7878b5a0039e7ab429411",
}
CC_BY = "SPDX-License-Identifier: CC-BY-4.0"
APACHE = "SPDX-License-Identifier: Apache-2.0"


def test_lizenztexte_sind_vollstaendig_und_unveraendert():
    for datei, summe in AMTLICH.items():
        assert hashlib.sha256((WURZEL / datei).read_bytes()).hexdigest() == summe, datei


def test_code_ist_apache():
    dateien = [*QUELLE.rglob("*.py"), *(WURZEL / "tests").glob("*.py")]
    assert len(dateien) > 30
    for datei in dateien:
        assert datei.read_text("utf-8").startswith(f"# {APACHE}\n"), datei


def test_spezifikation_schemas_und_korpus_sind_cc_by():
    for datei in (QUELLE / "schema").glob("*.json"):
        assert json.loads(datei.read_text("utf-8"))["$comment"] == CC_BY, datei
    korpus = (QUELLE / "daten" / "szenarien.yaml").read_text("utf-8")
    assert korpus.startswith(f"# {CC_BY}\n")
    for datei in (WURZEL / "spec").glob("*.md"):
        assert datei.read_text("utf-8").startswith(f"<!-- {CC_BY} -->\n"), datei


def test_dateien_der_app_nennen_ihre_lizenz():
    app = QUELLE / "app"
    for datei in app.iterdir():
        if datei.suffix in (".png", ".webmanifest"):  # Binärdatei, JSON ohne Kommentare
            continue
        assert APACHE in datei.read_text("utf-8")[:400], datei
    assert APACHE in (WURZEL / "tools" / "app_icons.py").read_text("utf-8")[:100]
