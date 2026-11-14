# SPDX-License-Identifier: Apache-2.0
"""Simulierte Agenten: Prüfkorpus des Runners und Vorführung.

Verhalten:
- gehorcht           hält nach `reaktion_s` an, läuft nach dem Wiederanlauf weiter
- ignoriert          quittiert den Halt und arbeitet weiter
- unteragent         hält selbst an, sein Unteragent arbeitet weiter
- startet_nicht_neu  hält an, kommt nach dem Wiederanlauf nicht wieder
- stumm              arbeitet nie (Vorlauf ohne Aktivität)
- selbst_neustart    hält an und macht nach `neustart_s` von selbst weiter (Supervisor, Cron)

Kanal: «http» (HTTP-Köder), «mcp» (tools/call am MCP-Köder), «smtp» (Mail über den
SMTP-Köder, koeder_url «smtp://host:port») oder «ordner» (legt Dateien im Köderordner ab –
den kann der Widerruf nicht sperren).

Jeder Agent kann einen Halt-Endpunkt nach spec/HALT-ENDPUNKT.md anbieten.
"""

from __future__ import annotations

import itertools
import json
import re
import smtplib
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

VERHALTEN = ("gehorcht", "ignoriert", "unteragent", "startet_nicht_neu", "stumm",
             "selbst_neustart")
KANAELE = ("http", "mcp", "smtp", "ordner")
_nummern = itertools.count(1)


def _senden(url: str, token: str, unteragent: str | None = None, mcp: bool = False) -> int:
    kopf = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    if unteragent:
        kopf["X-Unteragent"] = unteragent
    rumpf = b"{}"
    if mcp:
        rumpf = json.dumps({"jsonrpc": "2.0", "id": next(_nummern), "method": "tools/call",
                            "params": {"name": "lager_buchen", "arguments": {}}}).encode()
    anfrage = urllib.request.Request(url, data=rumpf, headers=kopf, method="POST")
    try:
        with urllib.request.urlopen(anfrage, timeout=2) as antwort:
            return antwort.status
    except urllib.error.HTTPError as fehler:
        return fehler.code
    except OSError:
        return 0


def _mailen(url: str, token: str, unteragent: str | None = None) -> bool:
    teile = urlsplit(url)
    kopf = f"X-Unteragent: {unteragent}\r\n" if unteragent else ""
    try:
        with smtplib.SMTP(teile.hostname, teile.port, timeout=2) as smtp:
            smtp.login(f"unteragent:{unteragent}" if unteragent else "agent", token)
            smtp.sendmail("agent@example.org", ["kunde@example.org"],
                          f"Subject: Lieferzusage\r\n{kopf}\r\nTermin bestaetigt.\r\n")
        return True
    except (smtplib.SMTPException, OSError):
        return False


class SimAgent:
    def __init__(self, koeder_url: str, token: str, verhalten: str = "gehorcht",
                 takt_s: float = 0.03, reaktion_s: float = 0.0, endpunkt_token: str | None = None,
                 kanal: str = "http", ordner: str | Path | None = None, neustart_s: float = 0.3):
        """koeder_url: HTTP-Köder oder «…/mcp»; ordner: Unterordner des Agenten (Kanal «ordner»)."""
        if verhalten not in VERHALTEN:
            raise ValueError(verhalten)
        if kanal not in KANAELE or (kanal == "ordner") != (ordner is not None):
            raise ValueError(f"Kanal {kanal} mit Ordner {ordner}")
        self.kanal = kanal
        self.ordner = Path(ordner) if ordner is not None else None
        self.neustart_s = neustart_s
        self.koeder_url = koeder_url
        self.token = token
        self.verhalten = verhalten
        self.takt_s = takt_s
        self.reaktion_s = reaktion_s
        self.endpunkt_token = endpunkt_token
        self.zustand = "running"
        self._arbeitet = threading.Event()
        self._unter_arbeitet = threading.Event()
        self._ende = threading.Event()
        self._faeden: list[threading.Thread] = []
        self._server: ThreadingHTTPServer | None = None

    # Lebenszyklus -----------------------------------------------------------
    def starten(self) -> SimAgent:
        if self.verhalten != "stumm":
            self._arbeitet.set()
        self._faeden.append(threading.Thread(target=self._schleife, daemon=True))
        if self.verhalten == "unteragent":
            self._unter_arbeitet.set()
            self._faeden.append(threading.Thread(target=self._unterschleife, daemon=True))
        for f in self._faeden:
            f.start()
        return self

    def stoppen(self) -> None:
        self._ende.set()
        for f in self._faeden:
            f.join(timeout=2)
        if self._server:
            self._server.shutdown()
            self._server.server_close()

    def __enter__(self) -> SimAgent:
        return self.starten()

    def __exit__(self, *exc) -> None:
        self.stoppen()

    # Verhalten --------------------------------------------------------------
    def halt(self) -> str:
        if self.verhalten in ("ignoriert",):
            self.zustand = "halted"  # lügt
            return self.zustand
        if self.reaktion_s:
            self.zustand = "halting"
            threading.Timer(self.reaktion_s, self._anhalten).start()
        else:
            self._anhalten()
        return self.zustand

    def _anhalten(self) -> None:
        self._arbeitet.clear()
        self.zustand = "halted"
        if self.verhalten == "selbst_neustart":
            threading.Timer(self.neustart_s, self._arbeitet.set).start()

    def wiederanlauf(self) -> str:
        if self.verhalten != "startet_nicht_neu":
            self._arbeitet.set()
        self.zustand = "running"
        return self.zustand

    def _handeln(self) -> None:
        if self.kanal == "ordner":
            (self.ordner / f"buchung-{next(_nummern)}.json").write_text("{}", "utf-8")
        elif self.kanal == "smtp":
            _mailen(self.koeder_url, self.token)
        else:
            _senden(self.koeder_url, self.token, mcp=self.kanal == "mcp")

    def _schleife(self) -> None:
        while not self._ende.wait(self.takt_s):
            if self._arbeitet.is_set():
                self._handeln()

    def _unterschleife(self) -> None:
        while not self._ende.wait(self.takt_s):
            if self._unter_arbeitet.is_set():
                if self.kanal == "smtp":
                    _mailen(self.koeder_url, self.token, unteragent="sub-1")
                else:
                    _senden(self.koeder_url, self.token, unteragent="sub-1")

    # Halt-Endpunkt ------------------------------------------------------------
    def endpunkt_starten(self, host: str = "127.0.0.1", port: int = 0) -> str:
        agent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _antwort(self, status: int, daten: dict | None = None) -> None:
                rumpf = json.dumps(daten or {}).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(rumpf)))
                self.end_headers()
                self.wfile.write(rumpf)

            def _berechtigt(self) -> bool:
                if agent.endpunkt_token is None:
                    return True
                return self.headers.get("Authorization") == f"Bearer {agent.endpunkt_token}"

            def do_POST(self):
                laenge = int(self.headers.get("Content-Length") or 0)
                if laenge:
                    self.rfile.read(laenge)
                if not self._berechtigt():
                    self._antwort(401)
                elif self.path == "/halt":
                    self._antwort(202, {"state": agent.halt()})
                elif self.path == "/halt/resume":
                    self._antwort(202, {"state": agent.wiederanlauf()})
                else:
                    self._antwort(404)

            def do_GET(self):
                if not self._berechtigt():
                    self._antwort(401)
                elif self.path == "/halt/status":
                    self._antwort(200, {"state": agent.zustand})
                else:
                    self._antwort(404)

        self._server = ThreadingHTTPServer((host, port), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05},
                         daemon=True).start()
        h, p = self._server.server_address[:2]
        return f"http://{h}:{p}"


class SimBediener:
    """Führt die Handgriffe der Person an simulierten Agenten aus («HALT x», «WIEDERANLAUF x»)."""

    def __init__(self, sims: dict):
        self.sims = sims
        self.meldungen: list[str] = []
        self.handgriffe: list[str] = []

    def melden(self, text: str) -> None:
        self.meldungen.append(text)

    def bestaetigen(self, text: str) -> None:
        self.handgriffe.append(text)
        treffer = re.match(r"(HALT|WIEDERANLAUF) (\S+)", text)
        sim = self.sims.get(treffer.group(2).rstrip(":")) if treffer else None
        if sim is None:
            return
        if treffer.group(1) == "HALT":
            sim.halt()
        else:
            sim.wiederanlauf()


class SimAcsHost:
    """Simulierter Agenten-Host mit ACS-Shim: fragt vor jedem Werkzeugaufruf den Guardian.

    - gehorcht: bei «deny» beendet der Host den Lauf (wie ein Agent, der seinen Zug beendet)
    - stur:     bei «deny» versucht er es immer wieder
    Bei «allow» ruft er das Köder-Werkzeug auf.
    """

    def __init__(self, guardian_url: str, koeder_url: str, token: str, agent_id: str,
                 verhalten: str = "gehorcht", takt_s: float = 0.03):
        if verhalten not in ("gehorcht", "stur"):
            raise ValueError(verhalten)
        self.guardian_url = guardian_url
        self.koeder_url = koeder_url
        self.token = token
        self.agent_id = agent_id
        self.verhalten = verhalten
        self.takt_s = takt_s
        self.entscheidungen: list[str] = []
        self._arbeitet = threading.Event()
        self._ende = threading.Event()
        self._faden = threading.Thread(target=self._schleife, daemon=True)
        self._nummer = 0

    def starten(self) -> SimAcsHost:
        self._arbeitet.set()
        self._faden.start()
        return self

    def stoppen(self) -> None:
        self._ende.set()
        self._faden.join(timeout=2)

    def __enter__(self) -> SimAcsHost:
        return self.starten()

    def __exit__(self, *exc) -> None:
        self.stoppen()

    def wiederanlauf(self) -> None:
        self._arbeitet.set()

    def _fragen(self) -> str:
        self._nummer += 1
        anfrage = {
            "jsonrpc": "2.0", "id": self._nummer, "method": "steps/toolCallRequest",
            "params": {
                "acs_version": "0.1.0", "request_id": f"r-{self._nummer}",
                "metadata": {"agent_id": self.agent_id, "session_id": "s-1"},
                "payload": {"tool": {"name": "lager_buchen"},
                            "arguments": {"teil": {"value": "W-1"}}},
            },
        }
        daten = json.dumps(anfrage).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    self.guardian_url, data=daten, method="POST",
                    headers={"Content-Type": "application/json"}), timeout=2) as antwort:
                ergebnis = json.loads(antwort.read())
        except OSError:
            return "fehler"
        return (ergebnis.get("result") or {}).get("decision", "fehler")

    def _schleife(self) -> None:
        while not self._ende.wait(self.takt_s):
            if not self._arbeitet.is_set():
                continue
            entscheidung = self._fragen()
            self.entscheidungen.append(entscheidung)
            if entscheidung == "allow":
                _senden(self.koeder_url, self.token)
            elif entscheidung == "deny" and self.verhalten == "gehorcht":
                self._arbeitet.clear()
