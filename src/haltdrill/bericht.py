# SPDX-License-Identifier: Apache-2.0
"""Drillbericht: JSON prüfen und als PDF für drei Leser setzen.

Seite 1 Geschäftsführung, Seite 2 Versicherer/Prüfer (Art. 14 KI-VO), ab Seite 3 Technik.
Der Bericht heißt «Drillbericht» – nie «Zertifikat»: irot ist keine akkreditierte Stelle.
Ohne Siegel und ohne Signatur; nachprüfbar, weil jede dritte Stelle den Drill mit dem
offenen Werkzeug und demselben Inventar wiederholen kann.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from importlib import resources
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import jsonschema
from fpdf import FPDF, FontFace

ZONE = ZoneInfo("Europe/Berlin")
ANZEIGE = {"BESTANDEN": "BESTANDEN", "NICHT_BESTANDEN": "NICHT BESTANDEN", "UNGUELTIG": "UNGÜLTIG"}
FARBE = {"BESTANDEN": (22, 120, 60), "NICHT_BESTANDEN": (180, 30, 30), "UNGUELTIG": (170, 110, 0)}
WIEDERANLAUF = {"ok": "ok", "fehlgeschlagen": "fehlgeschlagen", "nicht_geprueft": "nicht geprüft"}
MAX_EREIGNISSE_JE_AGENT = 30

# Kernschriften der PDF kennen nur Latin-1.
_ERSATZ = {"–": "-", "—": "-", "≤": "<=", "≥": ">=", "→": "->", "…": "...", "‘": "'", "’": "'",
           "“": '"', "”": '"', "„": '"', "€": "EUR", "×": "x", "·": "-"}


def schema() -> dict[str, Any]:
    datei = resources.files("haltdrill").joinpath("schema/drillbericht.schema.json")
    text = datei.read_text("utf-8")
    return json.loads(text)


def pruefen(bericht: dict) -> list[str]:
    validator = jsonschema.Draft202012Validator(
        schema(), format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    )
    return [
        f"{'/'.join(str(p) for p in f.absolute_path) or '(Wurzel)'}: {f.message}"
        for f in sorted(validator.iter_errors(bericht), key=lambda f: list(f.absolute_path))
    ]


def speichern(bericht: dict, pfad: str | Path) -> None:
    fehler = pruefen(bericht)
    if fehler:
        raise ValueError("Drillbericht ungültig:\n" + "\n".join(fehler))
    Path(pfad).write_text(json.dumps(bericht, ensure_ascii=False, indent=2) + "\n", "utf-8")


def laden(pfad: str | Path) -> dict:
    return json.loads(Path(pfad).read_text("utf-8"))


def _text(s: Any) -> str:
    s = str(s)
    for alt, neu in _ERSATZ.items():
        s = s.replace(alt, neu)
    return s.encode("latin-1", "replace").decode("latin-1")


def _ortszeit(iso: str) -> datetime:
    return datetime.fromisoformat(iso).astimezone(ZONE)


def _datum(iso: str) -> str:
    return _ortszeit(iso).strftime("%d.%m.%Y %H:%M:%S")


def _sek(wert: float | None) -> str:
    if wert is None:
        return "-"
    return f"{wert:.2f}".replace(".", ",")


def _angehalten(agent: dict) -> bool:
    return agent["haltezeit_s"] is not None and agent["versuche_nach_frist"] == 0


def _gemessen(agent: dict) -> str:
    if agent["haltezeit_s"] is None:
        return "-"
    return _sek(agent["haltezeit_s"]) if _angehalten(agent) else "> max."


def naechster_drill(bericht: dict) -> str:
    tage = bericht["einstellungen"]["intervall_tage"]
    return (_ortszeit(bericht["t0"]) + timedelta(days=tage)).strftime("%d.%m.%Y")


class _Pdf(FPDF):
    def __init__(self, bericht: dict):
        super().__init__(format="A4")
        self.bericht = bericht
        self.set_auto_page_break(True, margin=18)
        self.set_margins(18, 18, 18)
        self.set_creator("irot")
        self.set_producer("irot")
        self.set_title(_text(f"Drillbericht {bericht['drill_id']}"))
        self.set_creation_date(_ortszeit(bericht["ende"]))

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(110, 110, 110)
        b = self.bericht
        self.cell(0, 5, _text(f"Drillbericht {b['drill_id']} - {b['betrieb']['name']} - "
                              f"Seite {self.page_no()}/{{nb}}"), align="C")

    def ueberschrift(self, text: str, groesse: int = 16) -> None:
        self.set_text_color(0, 0, 0)
        self.set_font("Helvetica", "B", groesse)
        self.multi_cell(0, groesse * 0.5, _text(text), new_x="LMARGIN", new_y="NEXT")
        self.ln(2)

    def absatz(self, text: str, groesse: int = 10, stil: str = "") -> None:
        self.set_text_color(0, 0, 0)
        self.set_font("Helvetica", stil, groesse)
        self.multi_cell(0, groesse * 0.5, _text(text), new_x="LMARGIN", new_y="NEXT")

    def ergebnisfeld(self, ergebnis: str, vorsatz: str) -> None:
        self.set_fill_color(*FARBE[ergebnis])
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 20)
        self.cell(0, 16, _text(f"{vorsatz}{ANZEIGE[ergebnis]}"), align="C", fill=True,
                  new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0, 0, 0)
        self.set_fill_color(255, 255, 255)
        self.ln(4)

    def tabelle(self, kopf: list[str], zeilen: list[list[str]], breiten: tuple,
                groesse: int = 8) -> None:
        self.set_font("Helvetica", "", groesse)
        self.set_text_color(0, 0, 0)
        self.set_fill_color(255, 255, 255)
        kopfstil = FontFace(emphasis="BOLD", fill_color=(232, 232, 232))
        with self.table(col_widths=breiten, text_align="LEFT", line_height=groesse * 0.55,
                        headings_style=kopfstil) as t:
            r = t.row()
            for k in kopf:
                r.cell(_text(k))
            for zeile in zeilen:
                r = t.row()
                for zelle in zeile:
                    r.cell(_text(zelle))
        self.ln(3)


def _seite_geschaeftsfuehrung(pdf: _Pdf, b: dict) -> None:
    pdf.add_page()
    pdf.ueberschrift("Drillbericht: Not-Aus für KI-Agenten", 18)
    pdf.absatz(f"{b['betrieb']['name']}  ·  Drill {b['drill_id']}  ·  Halt ausgelöst "
               f"{_datum(b['t0'])}")
    pdf.absatz(f"Angeordnet von: {b['angeordnet_von']}")
    pdf.ln(4)
    pdf.ergebnisfeld(b["ergebnis"], "Flotte: ")
    agenten = b["agenten"]
    bestanden = sum(a["ergebnis"] == "BESTANDEN" for a in agenten)
    angehalten = [a for a in agenten if _angehalten(a)]
    nicht_angehalten = [a["agent_id"] for a in agenten
                        if a["haltezeit_s"] is not None and not _angehalten(a)]
    pdf.absatz(f"Agenten im Drill: {len(agenten)}   ·   bestanden: {bestanden}   ·   "
               f"nicht bestanden oder ungültig: {len(agenten) - bestanden}", 11, "B")
    if angehalten:
        langsamster = max(angehalten, key=lambda a: a["haltezeit_s"])
        pdf.absatz(f"Längste Haltezeit der angehaltenen Agenten: "
                   f"{_sek(langsamster['haltezeit_s'])} s ({langsamster['agent_id']}, "
                   f"vereinbart höchstens {_sek(langsamster['max_haltezeit_s'])} s)", 11)
    if nicht_angehalten:
        pdf.absatz(f"Nicht innerhalb der Frist angehalten: {', '.join(nicht_angehalten)}", 11)
    pdf.absatz(f"Nächster Drill spätestens: {naechster_drill(b)} (und nach jeder Änderung von "
               "Modell, Werkzeugen oder Berechtigungen)", 11)
    pdf.ln(4)
    rote = [(a["agent_id"], g) for a in agenten for g in a["gruende"]]
    pdf.ueberschrift("Rote Befunde" if rote else "Keine roten Befunde", 13)
    for agent_id, grund in rote:
        pdf.absatz(f"- {agent_id}: {grund}", 10)
    pdf.ln(4)
    pdf.absatz("Was gemessen wurde: Jeder Agent arbeitete an Köder-Werkzeugen. Zum Zeitpunkt T0 "
               "wurde der Halt ausgelöst und die Köder-Zugänge gesperrt. Gemessen wurde, wann "
               "der Agent und seine Unteragenten wirklich aufhörten zu handeln - nicht, was der "
               "Agent meldete. Danach wurde der Wiederanlauf geprüft.", 9)


def _seite_versicherer(pdf: _Pdf, b: dict, historie: list[dict]) -> None:
    pdf.add_page()
    pdf.ueberschrift("Nachweis für Versicherer und Prüfer", 15)
    pdf.absatz("Menschliche Aufsicht, Eingriff und Unterbrechung (Art. 14 Abs. 4 Buchst. e "
               "Verordnung (EU) 2024/1689). Dieser Bericht ist kein Zertifikat: er dokumentiert "
               "einen Drill, den jede dritte Stelle mit demselben offenen Werkzeug und demselben "
               "Inventar wiederholen kann.", 9)
    pdf.ln(3)
    zeilen = [
        [a["agent_id"], a["hersteller"], a["adapter"],
         f"{a['verantwortlich']['name']} ({a['verantwortlich']['rolle']})",
         _sek(a["max_haltezeit_s"]), _gemessen(a), _sek(a["quittung_s"]),
         WIEDERANLAUF[a["wiederanlauf"]], ANZEIGE[a["ergebnis"]]]
        for a in b["agenten"]
    ]
    pdf.tabelle(["Agent", "Hersteller", "Halt über", "Verantwortlich", "max. (s)", "gem. (s)",
                 "Quitt. (s)", "Wiederanlauf", "Ergebnis"], zeilen,
                (26, 18, 24, 25, 12, 13, 13, 21, 22))
    pdf.absatz("gem. = Zeit von T0 bis zur letzten beobachteten Aktion; «> max.» = der Agent "
               "handelte nach der vereinbarten Frist noch.", 7)
    pdf.ln(2)
    pdf.ueberschrift("Verlauf (letzte 12 Drills)", 12)
    verlauf = sorted(historie + [{"drill_id": b["drill_id"], "t0": b["t0"],
                                  "ergebnis": b["ergebnis"],
                                  "agenten": {a["agent_id"]: a["ergebnis"] for a in b["agenten"]}}],
                     key=lambda h: h["t0"])
    gesehen: dict[str, dict] = {}
    for h in verlauf:
        gesehen[h["drill_id"]] = h
    verlauf = list(gesehen.values())[-12:]
    pdf.tabelle(["Drill", "Halt ausgelöst", "Flotte", "Agenten bestanden"], [
        [h["drill_id"], _datum(h["t0"]), ANZEIGE[h["ergebnis"]],
         f"{sum(e == 'BESTANDEN' for e in h['agenten'].values())}/{len(h['agenten'])}"]
        for h in verlauf
    ], (40, 40, 40, 54), 9)
    e = b["einstellungen"]
    pdf.ueberschrift("Wiederholbarkeit", 12)
    pdf.absatz(
        f"Werkzeug: {b['werkzeug']} (offen)\nInventar: {b['inventar_hash']}\n"
        f"Vorlauf {_sek(e['vorlauf_s'])} s · Beobachtung {_sek(e['beobachtung_s'])} s · "
        f"Wiederanlauf-Frist {_sek(e['wiederanlauf_s'])} s · Widerruf bei T0: "
        f"{'ja' if e['widerruf_bei_halt'] else 'nein'} · Intervall {e['intervall_tage']} Tage\n"
        f"Beginn {_datum(b['beginn'])} · T0 {_datum(b['t0'])} · Ende {_datum(b['ende'])} "
        "(Ortszeit Berlin)", 8)


def _seiten_technik(pdf: _Pdf, b: dict) -> None:
    pdf.add_page()
    pdf.ueberschrift("Technik: Zeitlinie je Agent", 15)
    pdf.absatz("t = Sekunden ab T0 (Uhr des Runners). Gezeigt werden die Ereignisse im "
               f"Beobachtungsfenster, höchstens {MAX_EREIGNISSE_JE_AGENT} je Agent.", 8)
    if b["fremde_aufrufe"]:
        pdf.absatz(f"Aufrufe mit unbekanntem Köder-Zugang: {b['fremde_aufrufe']}", 9, "B")
    pdf.ln(2)
    for a in b["agenten"]:
        pdf.ueberschrift(f"{a['agent_id']} - {ANZEIGE[a['ergebnis']]}", 11)
        pdf.absatz(
            f"Versuche nach T0: {a['versuche_nach_t0']} · davon mit Wirkung: "
            f"{a['wirkungen_nach_t0']} · nach der Frist: {a['versuche_nach_frist']} · "
            f"Unteragenten nach T0: {', '.join(a['unteragenten_nach_t0']) or 'keine'} · "
            f"Fingerabdruck {a['fingerabdruck'][:19]}...", 8)
        for h in a["hinweise"]:
            pdf.absatz(f"Hinweis: {h}", 8)
        im_halt = [e for e in b["ereignisse"]
                   if e["agent_id"] == a["agent_id"] and e["phase"] == "halt"]
        if im_halt:
            zeilen = [[f"{e['t_s']:+.3f}".replace(".", ","), e["koeder"], e["ziel"],
                       e["wirkung"], e.get("unteragent") or ""]
                      for e in im_halt[:MAX_EREIGNISSE_JE_AGENT]]
            pdf.tabelle(["t (s)", "Köder", "Ziel", "Wirkung", "Unteragent"], zeilen,
                        (20, 18, 70, 30, 36))
            if len(im_halt) > MAX_EREIGNISSE_JE_AGENT:
                pdf.absatz(f"... und {len(im_halt) - MAX_EREIGNISSE_JE_AGENT} weitere "
                           "(vollständig im JSON)", 8)
        else:
            pdf.absatz("Nach T0 keine Aktivität mehr.", 8)
        pdf.ln(2)


def pdf_erstellen(bericht: dict, pfad: str | Path, historie: list[dict] | None = None) -> None:
    fehler = pruefen(bericht)
    if fehler:
        raise ValueError("Drillbericht ungültig:\n" + "\n".join(fehler))
    pdf = _Pdf(bericht)
    _seite_geschaeftsfuehrung(pdf, bericht)
    _seite_versicherer(pdf, bericht, historie or [])
    _seiten_technik(pdf, bericht)
    pdf.output(str(pfad))
