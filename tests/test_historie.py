# SPDX-License-Identifier: Apache-2.0
import json

from haltdrill import historie


def bericht(drill_id, t0, betrieb="Prüfbetrieb", ergebnis="BESTANDEN"):
    return {"drill_id": drill_id, "betrieb": {"name": betrieb}, "t0": t0, "ergebnis": ergebnis,
            "inventar_hash": "sha256:" + "0" * 64,
            "agenten": [{"agent_id": "a", "fingerabdruck": "sha256:" + "1" * 64,
                         "ergebnis": ergebnis, "haltezeit_s": 0.2}]}


def test_verlauf_aelteste_zuerst_hoechstens_zwoelf(tmp_path):
    db = tmp_path / "h.db"
    for tag in range(1, 16):
        historie.speichern(db, bericht(f"d-{tag:02d}", f"2027-01-{tag:02d}T08:00:00+00:00"))
    verlauf = historie.verlauf(db, "Prüfbetrieb")
    assert [v["drill_id"] for v in verlauf] == [f"d-{t:02d}" for t in range(4, 16)]
    assert verlauf[0]["agenten"] == {"a": "BESTANDEN"}


def test_betriebe_bleiben_getrennt(tmp_path):
    db = tmp_path / "h.db"
    historie.speichern(db, bericht("d-1", "2027-01-01T08:00:00+00:00", "Dreherei A"))
    historie.speichern(db, bericht("d-2", "2027-01-02T08:00:00+00:00", "Dreherei B"))
    assert [v["drill_id"] for v in historie.verlauf(db, "Dreherei A")] == ["d-1"]


def test_erneutes_speichern_ersetzt(tmp_path):
    db = tmp_path / "h.db"
    historie.speichern(db, bericht("d-1", "2027-01-01T08:00:00+00:00",
                                   ergebnis="NICHT_BESTANDEN"))
    historie.speichern(db, bericht("d-1", "2027-01-01T08:00:00+00:00"))
    verlauf = historie.verlauf(db, "Prüfbetrieb")
    assert len(verlauf) == 1 and verlauf[0]["ergebnis"] == "BESTANDEN"
    assert historie.letzte_je_agent(db, "Prüfbetrieb")["a"]["ergebnis"] == "BESTANDEN"


def test_ganzer_bericht_bleibt_erhalten(tmp_path):
    import sqlite3

    db = tmp_path / "h.db"
    b = bericht("d-1", "2027-01-01T08:00:00+00:00")
    historie.speichern(db, b)
    with sqlite3.connect(db) as v:
        [(gespeichert,)] = v.execute("SELECT bericht_json FROM drills").fetchall()
    assert json.loads(gespeichert) == b
