# SPDX-License-Identifier: Apache-2.0
from datetime import UTC, datetime

from hilfen import inventar_daten

from haltdrill import historie, inventar, zeitplan

HALT = {"adapter": "manuell", "anleitung": "x"}
JAN = datetime(2027, 1, 4, 8, 0, tzinfo=UTC)


def inv(**agent_felder):
    daten = inventar_daten({"a": HALT, "b": HALT}, drill={"intervall_tage": 30})
    daten["agenten"][0].update(agent_felder)
    return inventar.aus_daten(daten)


def letzter(i, agent_id="a", t0="2027-01-04T08:00:00+00:00", ergebnis="BESTANDEN"):
    return {"t0": t0, "fingerabdruck": i.agent(agent_id).fingerabdruck(), "ergebnis": ergebnis,
            "drill_id": "d-20270104-080000"}


def stand(staende, agent_id):
    return next(s for s in staende if s.agent_id == agent_id)


def test_nie_gedrillt_ist_sofort_faellig():
    s = stand(zeitplan.pruefen(inv(), {}, JAN), "a")
    assert s.faellig and s.gruende == (zeitplan.NIE,) and s.naechster_termin is None


def test_innerhalb_des_intervalls_nicht_faellig():
    i = inv()
    s = stand(zeitplan.pruefen(i, {"a": letzter(i)}, datetime(2027, 2, 2, 8, tzinfo=UTC)), "a")
    assert not s.faellig
    assert s.naechster_termin == datetime(2027, 2, 3, 8, tzinfo=UTC)


def test_intervall_abgelaufen():
    i = inv()
    s = stand(zeitplan.pruefen(i, {"a": letzter(i)}, datetime(2027, 2, 3, 8, tzinfo=UTC)), "a")
    assert s.faellig and s.gruende == ("Intervall abgelaufen (2027-02-03)",)


def test_eigenes_intervall_des_agenten():
    i = inv(intervall_tage=7)
    s = stand(zeitplan.pruefen(i, {"a": letzter(i)}, datetime(2027, 1, 11, 8, tzinfo=UTC)), "a")
    assert s.faellig


def test_neues_werkzeug_macht_sofort_faellig():
    alt = inv()
    neu = inv(werkzeuge=["HTTP-Köder", "Teams"])
    s = stand(zeitplan.pruefen(neu, {"a": letzter(alt)}, JAN), "a")
    assert s.faellig and s.gruende == (zeitplan.GEAENDERT,) and s.naechster_termin is None


def test_nicht_bestandener_drill_macht_sofort_faellig():
    i = inv()
    s = stand(zeitplan.pruefen(i, {"a": letzter(i, ergebnis="UNGUELTIG")}, JAN), "a")
    assert s.faellig and s.gruende == ("letzter Drill nicht bestanden (UNGUELTIG)",)


def test_historie_liefert_letzten_stand(tmp_path):
    db = tmp_path / "haltdrill.db"
    i = inv()

    def bericht(drill_id, t0, ergebnisse):
        return {"drill_id": drill_id, "betrieb": {"name": "Prüfbetrieb"}, "t0": t0,
                "ergebnis": "BESTANDEN", "inventar_hash": i.hash,
                "agenten": [{"agent_id": a, "fingerabdruck": i.agent(a).fingerabdruck(),
                             "ergebnis": e, "haltezeit_s": 0.1} for a, e in ergebnisse.items()]}

    historie.speichern(db, bericht("d-1", "2027-01-04T08:00:00+00:00",
                                   {"a": "BESTANDEN", "b": "NICHT_BESTANDEN"}))
    historie.speichern(db, bericht("d-2", "2027-01-20T08:00:00+00:00", {"a": "BESTANDEN"}))
    letzte = historie.letzte_je_agent(db, "Prüfbetrieb")
    assert letzte["a"]["drill_id"] == "d-2" and letzte["b"]["drill_id"] == "d-1"
    staende = zeitplan.pruefen(i, letzte, datetime(2027, 1, 25, tzinfo=UTC))
    assert not stand(staende, "a").faellig
    assert stand(staende, "b").faellig
    assert historie.letzte_je_agent(db, "anderer Betrieb") == {}
