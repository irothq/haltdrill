# SPDX-License-Identifier: Apache-2.0
"""Revision 13.11.: Namen in den Tabellen des PDFs dürfen nicht mitten im Wort umbrechen."""

import copy
import re

from hilfen import ergebnis_je_agent, manuelles_inventar
from pypdf import PdfReader

from haltdrill import bericht as br
from haltdrill.runner import drill_ausfuehren


def test_adaptername_bricht_im_pdf_nicht_mitten_im_wort(tmp_path):
    inv = manuelles_inventar(["a"])
    b = drill_ausfuehren(inv, wiederanlauf=False)  # ohne Agent: UNGUELTIG, reicht fürs Layout
    b = copy.deepcopy(b)
    for a in b["agenten"]:
        a["adapter"] = "halt-endpunkt"
        a["agent_id"] = "buero-assistent"
    for e in b["ereignisse"]:
        e["agent_id"] = "buero-assistent"
    assert ergebnis_je_agent(b)
    pdf = tmp_path / "b.pdf"
    br.pdf_erstellen(b, pdf, [])
    seite2 = PdfReader(str(pdf)).pages[1].extract_text()
    # Die Spalte «Halt über» darf nicht in «halt-endpunk» und «t» zerfallen.
    assert re.search(r"halt-endpunkt\b", seite2), seite2
