# SPDX-License-Identifier: Apache-2.0
"""Gemeinsame Bausteine der Runner-Prüfungen."""

from __future__ import annotations

import json
import threading
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from haltdrill import inventar
from haltdrill.koeder import Koederpark
from haltdrill.runner import drill_ausfuehren
from haltdrill.simulator import SimAgent, SimBediener  # noqa: F401 (von Prüfungen genutzt)

KURZ = {"vorlauf_s": 1, "beobachtung_s": 0.6, "wiederanlauf_s": 0.5, "widerruf_bei_halt": True}


def token(agent_id: str) -> str:
    return f"tok-{agent_id}-01"


def inventar_daten(agenten: dict[str, dict], max_s: float = 0.2, drill=None) -> dict:
    """agenten: id → halt-Block."""
    return {
        "version": 1,
        "betrieb": {"name": "Prüfbetrieb"},
        "drill": {**KURZ, **(drill or {})},
        "koeder": {"http_port": 0, "mcp_port": 0},
        "agenten": [
            {
                "id": agent_id,
                "hersteller": "Simulator",
                "werkzeuge": ["HTTP-Köder"],
                "verantwortlich": {"name": "Prüferin", "rolle": "Test"},
                "max_haltezeit_s": max_s,
                "koeder_token": token(agent_id),
                "halt": halt,
            }
            for agent_id, halt in agenten.items()
        ],
    }


def manuelles_inventar(agent_ids, max_s=0.2, drill=None):
    halt = {"adapter": "manuell", "anleitung": "Simulator anhalten"}
    return inventar.aus_daten(inventar_daten({i: halt for i in agent_ids}, max_s, drill))


def ergebnis_je_agent(bericht: dict) -> dict:
    return {a["agent_id"]: a for a in bericht["agenten"]}


def drill_mit_sims(verhalten: dict[str, str], max_s=0.2, reaktion=None, **kw):
    """Startet je Agent einen simulierten Agenten im angegebenen Verhalten."""
    inv = manuelles_inventar(list(verhalten), max_s=max_s)
    reaktion = reaktion or {}
    with ExitStack() as stapel:
        park = stapel.enter_context(Koederpark({token(i): i for i in verhalten}))
        sims = {
            i: stapel.enter_context(
                SimAgent(park.http.adresse + "/auftrag", token(i), v, reaktion_s=reaktion.get(i, 0))
            )
            for i, v in verhalten.items()
        }
        bediener = SimBediener(sims)
        bericht = drill_ausfuehren(inv, park=park, bediener=bediener, **kw)
    return bericht, bediener


class Aufzeichnung:
    """Halt-Endpunkt, der jede Anordnung mitschreibt (Pfad und JSON-Rumpf)."""

    def __init__(self, zustand="halted"):
        gesehen = self.gesehen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                rumpf = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                gesehen.append((self.path, json.loads(rumpf or b"{}")))
                antwort = json.dumps({"state": zustand}).encode()
                self.send_response(202)
                self.send_header("Content-Length", str(len(antwort)))
                self.end_headers()
                self.wfile.write(antwort)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def stoppen(self):
        self.server.shutdown()
        self.server.server_close()
