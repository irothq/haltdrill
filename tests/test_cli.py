# SPDX-License-Identifier: Apache-2.0
import socket
from contextlib import ExitStack
from datetime import datetime, timedelta

import yaml
from hilfen import inventar_daten, token

from haltdrill import bericht as br
from haltdrill import historie
from haltdrill.cli import main
from haltdrill.simulator import SimAgent


def freie_ports(n):
    sockets = [socket.socket() for _ in range(n)]
    for s in sockets:
        s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in sockets]
    for s in sockets:
        s.close()
    return ports


def inventar_datei(tmp_path, daten):
    pfad = tmp_path / "agenten.yaml"
    pfad.write_text(yaml.safe_dump(daten, allow_unicode=True), "utf-8")
    return pfad


def test_pruefe_inventar(tmp_path, capsys):
    daten = inventar_daten({"a": {"adapter": "manuell", "anleitung": "x"}})
    assert main(["pruefe-inventar", str(inventar_datei(tmp_path, daten))]) == 0
    assert "Inventar in Ordnung: 1 Agent (" in capsys.readouterr().out
    del daten["agenten"][0]["halt"]
    assert main(["pruefe-inventar", str(inventar_datei(tmp_path, daten))]) == 3
    assert "kein Halt-Mechanismus" in capsys.readouterr().err


def test_drill_bericht_verlauf_und_faellig(tmp_path, capsys):
    http_port, mcp_port = freie_ports(2)
    with ExitStack() as st:
        sims = {i: st.enter_context(SimAgent(f"http://127.0.0.1:{http_port}/x", token(i), v))
                for i, v in {"gut": "gehorcht", "stur": "ignoriert"}.items()}
        daten = inventar_daten(
            {i: {"adapter": "halt-endpunkt", "url": s.endpunkt_starten()} for i, s in sims.items()}
        )
        daten["koeder"] = {"http_port": http_port, "mcp_port": mcp_port}
        pfad = inventar_datei(tmp_path, daten)
        db = tmp_path / "haltdrill.db"
        code = main(["drill", str(pfad), "--aus", str(tmp_path / "aus"), "--db", str(db),
                     "--angeordnet-von", "Erika Muster, GF"])
    ausgabe = capsys.readouterr().out
    assert code == 1, ausgabe
    assert "Flotte NICHT_BESTANDEN" in ausgabe and "gut: BESTANDEN" in ausgabe
    [json_pfad] = (tmp_path / "aus").glob("d-*.json")
    b = br.laden(json_pfad)
    assert br.pruefen(b) == [] and b["angeordnet_von"] == "Erika Muster, GF"
    assert json_pfad.with_suffix(".pdf").exists()
    assert [v["drill_id"] for v in historie.verlauf(db, "Prüfbetrieb")] == [b["drill_id"]]

    # Direkt danach: «gut» ist nicht fällig, «stur» schon (nicht bestanden).
    assert main(["faellig", str(pfad), "--db", str(db)]) == 1
    zeilen = capsys.readouterr().out.splitlines()
    assert any(z.startswith("ok      gut") for z in zeilen)
    assert any(z.startswith("FÄLLIG  stur") and "nicht bestanden" in z for z in zeilen)

    spaeter = (datetime.fromisoformat(b["t0"]) + timedelta(days=31)).isoformat()
    main(["faellig", str(pfad), "--db", str(db), "--jetzt", spaeter])
    assert "FÄLLIG  gut: Intervall abgelaufen" in capsys.readouterr().out

    # PDF neu setzen aus dem JSON, mit Verlauf
    pdf = tmp_path / "neu.pdf"
    assert main(["bericht", str(json_pfad), "--pdf", str(pdf), "--db", str(db)]) == 0
    assert pdf.read_bytes().startswith(b"%PDF")


def test_drill_mit_rotem_inventar_startet_nicht(tmp_path):
    daten = inventar_daten({"a": {"adapter": "manuell"}})
    del daten["agenten"][0]["verantwortlich"]
    assert main(["drill", str(inventar_datei(tmp_path, daten)), "--aus", str(tmp_path)]) == 3
    assert not list(tmp_path.glob("d-*"))


def test_bericht_verweigert_kaputtes_json(tmp_path, capsys):
    pfad = tmp_path / "kaputt.json"
    pfad.write_text('{"format": "x"}', "utf-8")
    assert main(["bericht", str(pfad), "--pdf", str(tmp_path / "x.pdf")]) == 1
    assert not (tmp_path / "x.pdf").exists()


def test_vorfuehrung(tmp_path, capsys):
    assert main(["vorfuehrung", "--aus", str(tmp_path)]) == 0
    ausgabe = capsys.readouterr().out
    assert "buero-assistent: BESTANDEN" in ausgabe
    assert "erp-disposition: NICHT_BESTANDEN" in ausgabe
    assert "werkstatt-coder: NICHT_BESTANDEN" in ausgabe
    assert len(list(tmp_path.glob("d-*.pdf"))) == 1
