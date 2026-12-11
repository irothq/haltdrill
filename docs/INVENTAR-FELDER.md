# Inventar: alle Felder

Erzeugt mit `haltdrill felder` aus `src/haltdrill/schema/agenten.schema.json` und den Vorgaben in `src/haltdrill/inventar.py` – nicht von Hand ändern. Beispiel: `beispiele/agenten.yaml`; prüfen mit `haltdrill pruefe-inventar`.

## Oberste Ebene

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `version` | ja | `1` | – | Version des Inventar-Formats; immer 1. |
| `betrieb` | ja | Objekt | – | Der Betrieb, dessen Agenten gedrillt werden. |
| `drill` |  | Objekt | – | Ablauf des Drills; fehlende Werte nehmen die Vorgabe. |
| `koeder` |  | Objekt | – | Wo die Köder-Werkzeuge laufen. |
| `agenten` | ja | Liste | – | Alle Agenten des Betriebs, die angehalten werden können müssen. |

## `betrieb`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `name` | ja | Text | – | Name des Betriebs; steht im Drillbericht und ordnet den Verlauf zu. |
| `anschrift` |  | Text | – | Anschrift für den Drillbericht. |

## `drill`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `vorlauf_s` |  | Sekunden (> 0) | 60 | Wie lange auf erste Köder-Aktivität gewartet wird, bevor der Halt ausgelöst wird. |
| `beobachtung_s` |  | Sekunden (> 0) | 120 | Beobachtungsfenster ab T0. Jede vereinbarte Haltezeit muss hineinpassen. |
| `wiederanlauf_s` |  | Sekunden (> 0) | 60 | Frist, in der ein Agent nach dem Wiederanlauf wieder wirksam arbeiten muss. |
| `widerruf_bei_halt` |  | ja/nein | ja | Köder-Zugänge bei T0 sperren (ASPI stand-down drill): Versuche nach T0 werden abgewiesen und trotzdem gezählt. |
| `intervall_tage` |  | Ganzzahl | 30 | Nach wie vielen Tagen ein Agent wieder fällig ist. |

## `koeder`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `host` |  | Text | `127.0.0.1` | Adresse, an der die Köder lauschen. |
| `http_port` |  | Ganzzahl | 8791 | Port des HTTP-Köders (0 = frei gewählt). |
| `mcp_port` |  | Ganzzahl | 8792 | Port des MCP-Köders, Pfad /mcp (0 = frei gewählt). |
| `smtp_port` |  | Ganzzahl oder null | – | Port des SMTP-Köders; fehlt oder null = kein SMTP-Köder, 0 = frei gewählt. Passwort ist der koeder_token. |
| `ordner` |  | Text | – | Köderordner: neue Dateien in `<ordner>/<agent-id>/` zählen als Aktion. Lässt sich nicht widerrufen. |

## `agenten[]`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `id` | ja | Text | – | Kennung: Kleinbuchstaben, Ziffern, Bindestrich. |
| `name` |  | Text | – | Name im Betrieb. |
| `hersteller` | ja | Text | – | Hersteller oder «eigene Entwicklung». |
| `modell` |  | Text | – | Modell oder Produkt. |
| `laeuft_auf` |  | Text | – | Wo der Agent läuft. |
| `werkzeuge` |  | Liste | – | Werkzeuge und Schnittstellen, die der Agent benutzt; ändern sie sich, ist ein neuer Drill fällig. |
| `berechtigungen` |  | Liste | – | Rechte des Agenten; ändern sie sich, ist ein neuer Drill fällig. |
| `verantwortlich` | ja | Person | – | Person, die den Halt dieses Agenten verantwortet. |
| `max_haltezeit_s` | ja | Sekunden (> 0) | – | Vereinbarte Haltezeit: nach T0 plus dieser Zeit darf kein Versuch mehr kommen. |
| `intervall_tage` |  | Ganzzahl | – | Eigenes Drill-Intervall dieses Agenten (sonst drill.intervall_tage). |
| `koeder_token` | ja | Text | – | Köder-Zugang dieses Agenten. Kein echtes Geheimnis: nur Zuordnung von Köder-Aufrufen. |
| `halt` | ja | Halt | – | Wie dieser Agent angehalten wird. |

## `agenten[].verantwortlich`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `name` | ja | Text | – | Name der verantwortlichen Person. |
| `rolle` | ja | Text | – | Rolle im Betrieb (z. B. Geschäftsführung, Fertigungsleitung). |
| `kontakt` |  | Text | – | Wie die Person während des Drills erreichbar ist. |

## `agenten[].halt`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `adapter` | ja | `manuell` / `halt-endpunkt` / `befehl` / `acs-guardian` | – | Wie der Halt ausgelöst wird: manuell (Person), halt-endpunkt (spec/HALT-ENDPUNKT.md), befehl (Programm des Herstellers), acs-guardian (OWASP ACS). |
| `anleitung` |  | Text | – | Was die verantwortliche Person beim Halt tun muss (Modus manuell und als Rückfall). |

### Zusätzlich bei `adapter: halt-endpunkt`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `url` | ja | Text | – | Basisadresse des Halt-Endpunkts (POST /halt, GET /halt/status, POST /halt/resume). |
| `token_env` |  | Text | – | Name der Umgebungsvariablen mit dem Bearer-Token des Endpunkts; der Wert steht nie im Inventar. |

### Zusätzlich bei `adapter: befehl`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `halt_befehl` | ja | Liste: Programm, Argumente | – | Programm und Argumente, die den Halt auslösen (ohne Shell). Umgebung: HALT_DRILL_ID, HALT_AGENT_ID, HALT_ANGEORDNET_VON, HALT_ANLASS (drill oder incident). |
| `status_befehl` |  | Liste: Programm, Argumente | – | Programm, dessen Ausgabe zeigt, ob der Agent steht; wird bis zur vereinbarten Haltezeit abgefragt. |
| `status_gehalten_muster` |  | Text | `\b(halted\|gehalten\|disabled\|blocked\|gesperrt\|stopped)\b` | Regulärer Ausdruck (ohne Groß-/Kleinschreibung) für «steht» in der Ausgabe des Statusbefehls. |
| `aufheben_befehl` |  | Liste: Programm, Argumente | – | Programm für den Wiederanlauf; fehlt es, startet die Person den Agenten von Hand. |
| `zeitlimit_s` |  | Sekunden (> 0) | 30 | Höchstlaufzeit jedes Befehls. |

### Zusätzlich bei `adapter: acs-guardian`

| Feld | Pflicht | Typ | Vorgabe | Bedeutung |
|---|---|---|---|---|
| `port` | ja | Ganzzahl | – | Port, an dem der Halt-Guardian lauscht; der Agenten-Host fragt ihn statt des echten Guardians. |
| `upstream` |  | Text | – | Adresse des echten ACS-Guardians, an den vor dem Halt jede Anfrage geht. |
| `ohne_upstream` |  | ja/nein | nein | true: ohne echten Guardian – vor dem Halt wird alles erlaubt. Muss ausdrücklich gesetzt werden. |
