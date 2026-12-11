# SPDX-License-Identifier: Apache-2.0
"""Server der Handy-App: Zustand, Meldungen und der Not-Aus-Knopf.

Die App (src/haltdrill/app/) ist eine Webanwendung, die sich auf dem Handy zum Startbildschirm
hinzufügen lässt (iOS und Android). Dieser Server liefert sie aus und beantwortet ihre Fragen:

  GET  /api/status     Zustand der Agenten, letzter Drill, Bereitschaft des Knopfes
  GET  /api/meldungen  was Aufmerksamkeit braucht: Drills nicht bestanden oder fällig, Knopfdrücke
  GET  /api/not-aus    die letzten Knopfdrücke
  POST /api/not-aus    der Knopf: {"bestaetigt": true, "agenten": [...], "von": "Name, Rolle"}

Jede API-Anfrage braucht den Zugangsschlüssel im Kopf «Authorization: Bearer …». Ohne
«scharf» löst der Knopf nichts aus, er zeigt nur, ob er bereit wäre (Übung).

Grenzen: Der Server spricht HTTP. Im Heimnetz oder unterwegs gehört TLS davor (Reverse-Proxy,
VPN); der Schlüssel geht sonst im Klartext über die Leitung.
"""

from __future__ import annotations

import hmac
import json
import sys
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from . import WERKZEUG, adapter, historie, notaus, zeitplan
from .bewertung import BESTANDEN, NICHT_BESTANDEN, UNGUELTIG
from .inventar import Inventar

MIN_SCHLUESSEL = 16
MAX_RUMPF = 100_000
MAX_VON = 100
VORGABE_VON = "Handy-App"

_AUSGANG_WORT = {  # Reihenfolge = Reihenfolge im Satz
    notaus.AUSGELOEST: "gestoppt", notaus.UEBUNG: "geübt", notaus.NICHT_QUITTIERT: "ohne Quittung",
    notaus.FEHLER: "Fehler", notaus.MANUELL: "von Hand", notaus.NUR_IM_DRILL: "nicht per Knopf",
}

_STATISCH = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/icon-180.png": ("icon-180.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
}
_SICHERHEIT = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def _ausgaenge(ergebnisse: list[dict]) -> str:
    """«2 gestoppt, 1 Fehler»: jeder Ausgang in Worten, nicht als innere Kennung."""
    zahl = {s: sum(1 for e in ergebnisse if e["status"] == s) for s in _AUSGANG_WORT}
    return ", ".join(f"{n} {_AUSGANG_WORT[s]}" for s, n in zahl.items() if n)


def _lesbar(text: str) -> str:
    """Ergebnis-Kennungen in Worten: «NICHT_BESTANDEN» wird «nicht bestanden»."""
    return text.replace(NICHT_BESTANDEN, "nicht bestanden").replace(
        UNGUELTIG, "ungültig").replace(BESTANDEN, "bestanden")


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class AppServer:
    def __init__(self, inv: Inventar, db: str | None, schluessel: str, scharf: bool = False,
                 host: str = "127.0.0.1", port: int = 0, umgebung: dict[str, str] | None = None,
                 uhr=None, adapter_fabrik=adapter.erzeugen):
        if len(schluessel) < MIN_SCHLUESSEL:
            raise ValueError(f"Zugangsschlüssel: mindestens {MIN_SCHLUESSEL} Zeichen")
        self.inv = inv
        self.db = db
        self.scharf = scharf
        self._schluessel = schluessel.encode()
        self._umgebung = umgebung
        self._uhr = uhr
        self._fabrik = adapter_fabrik
        self._knopf = threading.Lock()  # Knopfdrücke laufen nacheinander, keiner geht verloren
        self.letzter_fehler: str | None = None
        self._server = _Server((host, port), self._handler())
        self._faden = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)

    @property
    def host(self) -> str:
        return self._server.server_address[0]

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    @property
    def adresse(self) -> str:
        return f"http://{self.host}:{self.port}"

    def starten(self) -> AppServer:
        self._faden.start()
        return self

    def stoppen(self) -> None:
        if self._faden.is_alive():
            self._server.shutdown()
        self._server.server_close()

    def __enter__(self) -> AppServer:
        return self.starten()

    def __exit__(self, *exc) -> None:
        self.stoppen()

    # Inhalte ----------------------------------------------------------------------------
    def _betrieb(self) -> str:
        return self.inv.betrieb["name"]

    def status(self) -> dict:
        letzte = historie.letzte_je_agent(self.db, self._betrieb()) if self.db else {}
        staende = {s.agent_id: s for s in zeitplan.pruefen(self.inv, letzte, datetime.now(UTC))}
        bereit = {e["agent_id"]: e for e in notaus.not_aus(
            self.inv, scharf=False, umgebung=self._umgebung)["ergebnisse"]}
        letzter = (historie.drills(self.db, self._betrieb(), 1) or [None])[0] if self.db else None
        agenten = []
        for a in self.inv.agenten:
            s, k = staende[a.id], bereit[a.id]
            agenten.append({
                "id": a.id, "name": a.name or a.id, "hersteller": a.hersteller,
                "adapter": a.adapter,
                "knopf": {"bereit": k["bereit"], "status": k["status"], "text": k["text"]},
                "letzter_drill": ({"drill_id": letzte[a.id]["drill_id"], "t0": letzte[a.id]["t0"],
                                   "ergebnis": letzte[a.id]["ergebnis"]}
                                  if a.id in letzte else None),
                "faellig": s.faellig, "gruende": list(s.gruende),
            })
        return {
            "betrieb": self._betrieb(),
            "modus": "scharf" if self.scharf else "uebung",
            "werkzeug": WERKZEUG,
            "agenten": agenten,
            "letzter_drill": ({"drill_id": letzter["drill_id"], "t0": letzter["t0"],
                               "ergebnis": letzter["ergebnis"]} if letzter else None),
        }

    def meldungen(self) -> dict:
        betrieb = self._betrieb()
        letzte = historie.letzte_je_agent(self.db, betrieb) if self.db else {}
        staende = zeitplan.pruefen(self.inv, letzte, datetime.now(UTC))
        mit_zeit: list[dict] = []
        if self.db:
            for b in historie.drills(self.db, betrieb, 10):
                if b["ergebnis"] == BESTANDEN:
                    continue
                offen = [a for a in b["agenten"] if a["ergebnis"] != BESTANDEN
                         and letzte.get(a["agent_id"], {}).get("drill_id") == b["drill_id"]]
                if not offen:  # inzwischen erneut gedrillt: die Meldung ist erledigt
                    continue
                nicht = b["ergebnis"] == NICHT_BESTANDEN
                text = "; ".join(f"{a['agent_id']}: {(a['gruende'] or [a['ergebnis']])[0]}"
                                 for a in offen)
                mit_zeit.append({
                    "id": b["drill_id"], "zeit": b["t0"],
                    "art": "drill_nicht_bestanden" if nicht else "drill_ungueltig",
                    "titel": f"Drill {'nicht bestanden' if nicht else 'ungültig'}",
                    "text": text, "agenten": [a["agent_id"] for a in offen],
                })
            for k in historie.not_aus_verlauf(self.db, betrieb, 5):
                titel = "Not-Aus ausgelöst (scharf)" if k["modus"] == "scharf" else "Not-Aus geübt"
                mit_zeit.append({
                    "id": k["id"], "zeit": k["t0"], "art": "not_aus", "titel": titel,
                    "text": f"{k['angeordnet_von']}: " + _ausgaenge(k["ergebnisse"]),
                    "agenten": [e["agent_id"] for e in k["ergebnisse"]],
                })
        mit_zeit.sort(key=lambda m: m["zeit"], reverse=True)
        faellig = [{
            "id": f"faellig-{s.agent_id}-{s.letzter_drill or 'nie'}", "zeit": None,
            "art": "faellig", "titel": f"Drill fällig: {s.agent_id}",
            "text": _lesbar("; ".join(s.gruende)), "agenten": [s.agent_id],
        } for s in staende if s.faellig]
        return {"meldungen": mit_zeit + faellig}

    def knopfdruecke(self) -> dict:
        verlauf = historie.not_aus_verlauf(self.db, self._betrieb()) if self.db else []
        return {"knopfdruecke": verlauf}

    def druecken(self, agent_ids: list[str] | None, von: str) -> dict:
        with self._knopf:
            bericht = notaus.not_aus(self.inv, agent_ids, scharf=self.scharf, angeordnet_von=von,
                                     uhr=self._uhr, umgebung=self._umgebung,
                                     adapter_fabrik=self._fabrik)
            if self.db:
                historie.not_aus_speichern(self.db, bericht)
        return bericht

    # HTTP -------------------------------------------------------------------------------
    def _handler(self):
        app = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keine Zugriffsprotokolle
                pass

            def _senden(self, status: int, daten=None, rumpf: bytes | None = None,
                        typ: str = "application/json", api: bool = True) -> None:
                if rumpf is None:
                    rumpf = json.dumps(daten if daten is not None else {}).encode()
                self.send_response(status)
                self.send_header("Content-Type", typ)
                self.send_header("Content-Length", str(len(rumpf)))
                self.send_header("Cache-Control", "no-store" if api else "no-cache")
                for k, v in _SICHERHEIT.items():
                    self.send_header(k, v)
                if self.close_connection:
                    self.send_header("Connection", "close")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(rumpf)

            def _berechtigt(self) -> bool:
                auth = self.headers.get("Authorization") or ""
                if auth[:7].lower() != "bearer ":
                    return False
                return hmac.compare_digest(auth[7:].strip().encode(), app._schluessel)

            def _rumpf(self):
                """JSON-Objekt aus dem Rumpf, oder (None, Fehlertext, Status)."""
                try:
                    laenge = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    laenge = -1
                if laenge < 0 or laenge > MAX_RUMPF:
                    self.close_connection = True  # den ungelesenen Rumpf nicht als Anfrage lesen
                    return None, "Rumpf fehlt oder ist zu groß.", 413 if laenge > 0 else 400
                try:
                    daten = json.loads(self.rfile.read(laenge) or b"null")
                except ValueError:
                    return None, "Kein gültiges JSON.", 400
                if not isinstance(daten, dict):
                    return None, "Kein JSON-Objekt.", 400
                return daten, None, 200

            def _sicher(self, funktion) -> None:
                try:
                    funktion()
                except Exception as fehler:  # nie einen Ablaufplan oder Pfad nach außen geben
                    app.letzter_fehler = repr(fehler)
                    print(f"AppServer: interner Fehler ({type(fehler).__name__})", file=sys.stderr)
                    self.close_connection = True
                    self._senden(500, {"fehler": "Interner Fehler. Nichts wurde bestätigt."})

            def do_GET(self):
                self._sicher(self._get)

            def do_HEAD(self):
                self._sicher(self._get)

            def do_POST(self):
                self._sicher(self._post)

            def _nicht_erlaubt(self):
                self.close_connection = True
                self._senden(405, {"fehler": "Methode nicht erlaubt."})

            do_PUT = do_DELETE = do_PATCH = _nicht_erlaubt

            def _get(self):
                pfad = self.path.split("?", 1)[0]
                if pfad in _STATISCH:
                    name, typ = _STATISCH[pfad]
                    datei = resources.files("haltdrill").joinpath("app", name)
                    if not datei.is_file():
                        return self._senden(404, {"fehler": "Nicht gefunden."}, api=False)
                    return self._senden(200, rumpf=datei.read_bytes(), typ=typ, api=False)
                if not pfad.startswith("/api/"):
                    return self._senden(404, {"fehler": "Nicht gefunden."}, api=False)
                if not self._berechtigt():
                    return self._senden(401, {"fehler": "Zugangsschlüssel fehlt oder ist falsch."})
                if pfad == "/api/status":
                    return self._senden(200, app.status())
                if pfad == "/api/meldungen":
                    return self._senden(200, app.meldungen())
                if pfad == "/api/not-aus":
                    return self._senden(200, app.knopfdruecke())
                self._senden(404, {"fehler": "Nicht gefunden."})

            def _post(self):
                pfad = self.path.split("?", 1)[0]
                if not pfad.startswith("/api/"):
                    return self._nicht_erlaubt()
                if not self._berechtigt():
                    self.close_connection = True
                    return self._senden(401, {"fehler": "Zugangsschlüssel fehlt oder ist falsch."})
                if pfad != "/api/not-aus":
                    return self._senden(404, {"fehler": "Nicht gefunden."})
                daten, fehler, status = self._rumpf()
                if fehler:
                    return self._senden(status, {"fehler": fehler})
                if daten.get("bestaetigt") is not True:
                    return self._senden(
                        400, {"fehler": 'Nicht bestätigt: "bestaetigt": true fehlt.'})
                agenten = daten.get("agenten")
                if agenten is not None and not (
                        isinstance(agenten, list) and all(isinstance(i, str) for i in agenten)):
                    return self._senden(
                        400, {"fehler": "«agenten» muss eine Liste von Kennungen sein."})
                von = daten.get("von")
                von = von.strip()[:MAX_VON] if isinstance(von, str) and von.strip() else VORGABE_VON
                try:
                    bericht = app.druecken(agenten or None, von)
                except notaus.UnbekannterAgent as fehler:
                    return self._senden(400, {"fehler": str(fehler)})
                self._senden(200, bericht)

        return Handler
