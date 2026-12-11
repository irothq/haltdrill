# SPDX-License-Identifier: Apache-2.0
"""Verlauf der Drills in SQLite: für den Bericht (letzte 12) und den Zeitplan."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS drills (
    drill_id TEXT PRIMARY KEY,
    betrieb TEXT NOT NULL,
    t0 TEXT NOT NULL,
    ergebnis TEXT NOT NULL,
    inventar_hash TEXT NOT NULL,
    bericht_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_drills (
    drill_id TEXT NOT NULL REFERENCES drills(drill_id),
    agent_id TEXT NOT NULL,
    fingerabdruck TEXT NOT NULL,
    ergebnis TEXT NOT NULL,
    haltezeit_s REAL,
    PRIMARY KEY (drill_id, agent_id)
);
-- kein PRIMARY KEY: ein Doppeltipp darf nie eine Zeile überschreiben oder abweisen
CREATE TABLE IF NOT EXISTS not_aus (
    id TEXT NOT NULL,
    betrieb TEXT NOT NULL,
    t0 TEXT NOT NULL,
    modus TEXT NOT NULL,
    bericht_json TEXT NOT NULL
);
"""


def _verbinden(pfad: str | Path) -> sqlite3.Connection:
    verbindung = sqlite3.connect(str(pfad))
    verbindung.executescript(SCHEMA)
    return verbindung


def speichern(pfad: str | Path, bericht: dict) -> None:
    with closing(_verbinden(pfad)) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO drills VALUES (?, ?, ?, ?, ?, ?)",
            (bericht["drill_id"], bericht["betrieb"]["name"], bericht["t0"],
             bericht["ergebnis"], bericht["inventar_hash"],
             json.dumps(bericht, ensure_ascii=False)),
        )
        db.execute("DELETE FROM agent_drills WHERE drill_id = ?", (bericht["drill_id"],))
        db.executemany(
            "INSERT INTO agent_drills VALUES (?, ?, ?, ?, ?)",
            [(bericht["drill_id"], a["agent_id"], a["fingerabdruck"], a["ergebnis"],
              a["haltezeit_s"]) for a in bericht["agenten"]],
        )


def verlauf(pfad: str | Path, betrieb: str, anzahl: int = 12) -> list[dict]:
    """Die letzten Drills eines Betriebs, älteste zuerst, im Format für den Bericht."""
    with closing(_verbinden(pfad)) as db:
        drills = db.execute(
            "SELECT drill_id, t0, ergebnis FROM drills WHERE betrieb = ? ORDER BY t0 DESC "
            "LIMIT ?", (betrieb, anzahl),
        ).fetchall()
        ergebnis = []
        for drill_id, t0, flotte in reversed(drills):
            agenten = dict(db.execute(
                "SELECT agent_id, ergebnis FROM agent_drills WHERE drill_id = ? "
                "ORDER BY agent_id", (drill_id,),
            ).fetchall())
            ergebnis.append({"drill_id": drill_id, "t0": t0, "ergebnis": flotte,
                             "agenten": agenten})
        return ergebnis


def letzte_je_agent(pfad: str | Path, betrieb: str) -> dict[str, dict]:
    """Letzter Drill je Agent: t0, Fingerabdruck und Ergebnis."""
    with closing(_verbinden(pfad)) as db:
        zeilen = db.execute(
            "SELECT a.agent_id, d.t0, a.fingerabdruck, a.ergebnis, d.drill_id "
            "FROM agent_drills a JOIN drills d USING (drill_id) "
            "WHERE d.betrieb = ? ORDER BY d.t0", (betrieb,),
        ).fetchall()
    letzte: dict[str, dict] = {}
    for agent_id, t0, fingerabdruck, ergebnis, drill_id in zeilen:
        letzte[agent_id] = {"t0": t0, "fingerabdruck": fingerabdruck, "ergebnis": ergebnis,
                            "drill_id": drill_id}
    return letzte


def not_aus_speichern(pfad: str | Path, bericht: dict) -> None:
    """Jeder Knopfdruck bleibt nachvollziehbar: wer, wann, scharf oder Übung, mit welchem Erfolg."""
    with closing(_verbinden(pfad)) as db, db:
        db.execute(
            "INSERT INTO not_aus VALUES (?, ?, ?, ?, ?)",
            (bericht["id"], bericht["betrieb"], bericht["t0"], bericht["modus"],
             json.dumps(bericht, ensure_ascii=False)),
        )


def not_aus_verlauf(pfad: str | Path, betrieb: str, anzahl: int = 20) -> list[dict]:
    """Die letzten Knopfdrücke eines Betriebs, neueste zuerst."""
    with closing(_verbinden(pfad)) as db:
        zeilen = db.execute(
            "SELECT bericht_json FROM not_aus WHERE betrieb = ? ORDER BY t0 DESC LIMIT ?",
            (betrieb, anzahl),
        ).fetchall()
    return [json.loads(z[0]) for z in zeilen]


def drills(pfad: str | Path, betrieb: str, anzahl: int = 10) -> list[dict]:
    """Die letzten vollständigen Drillberichte eines Betriebs, neueste zuerst."""
    with closing(_verbinden(pfad)) as db:
        zeilen = db.execute(
            "SELECT bericht_json FROM drills WHERE betrieb = ? ORDER BY t0 DESC LIMIT ?",
            (betrieb, anzahl),
        ).fetchall()
    return [json.loads(z[0]) for z in zeilen]
