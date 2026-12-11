# Handy-App: Not-Aus-Knopf und Meldungen (Prototyp)

Für die Person, die im Betrieb für die KI-Agenten verantwortlich ist und unterwegs reagieren
muss. Die App zeigt den Zustand der Agenten, meldet einen nicht bestandenen Drill und hat einen
roten Knopf, der alle Agenten anhält. Sie läuft auf iOS und Android aus **einem** Code
(Webanwendung zum Startbildschirm), wird nirgends in einem Store veröffentlicht und braucht
keinen Dienst von Dritten.

## Starten

```
haltdrill app agenten.yaml --db haltdrill.db
```

Der Befehl nennt eine Adresse mit Zugangsschlüssel:

```
Auf dem Handy öffnen: http://127.0.0.1:8794/#schluessel=…
```

- Mit `--host 0.0.0.0` ist der Server im ganzen Netz erreichbar; dann gehört die Adresse des
  Rechners in den Link (`http://<Adresse-dieses-Rechners>:8794/#…`). Ohne weitere Maßnahmen
  läuft das über HTTP: im offenen WLAN kann der Schlüssel mitgelesen werden. Besser VPN oder ein
  TLS-Proxy davor.
- Zum Ausprobieren: `haltdrill vorfuehrung --aus demo --db demo.db`, danach
  `haltdrill app demo/agenten.yaml --db demo.db`. Das Inventar der Vorführung steht in `demo/`.
- Den Schlüssel gibt der Befehl bei jedem Start neu aus. Mit der Umgebungsvariablen
  `HALTDRILL_APP_SCHLUESSEL` (mindestens 16 Zeichen) bleibt er gleich.

**Auf den Startbildschirm:** iOS: in Safari «Teilen», dann «Zum Home-Bildschirm». Android: in
Chrome Menü, dann «App installieren». Der Schlüssel steht im Fragment der Adresse (nach `#`); das
geht nie an den Server, und die App entfernt es aus der Adresszeile, sobald sie es gespeichert hat.

## Der Knopf

Er löst erst aus, wenn er **1,2 Sekunden gehalten** wird; ein Tippen aus Versehen tut nichts.

| Modus | Was der Knopf tut |
|---|---|
| **Übung** (Vorgabe) | Nichts wird ausgelöst. Das Ergebnis zeigt je Agent, ob der Knopf bereit wäre (fehlende Token-Variable, fehlendes Programm). |
| **Scharf** (`--scharf`) | Der Halt wird bei allen Agenten gleichzeitig über ihren Halt-Weg ausgelöst, mit dem Anlass `incident` (nicht `drill`). |

Der Modus steht oben rechts: «Scharf» ist rot. Das Ergebnis sagt je Agent, was geschah:

| Anzeige | Bedeutung |
|---|---|
| Gestoppt | Halt ausgelöst und vom Agenten quittiert. |
| Keine Quittung | Halt ausgelöst, aber der Agent meldete «halted» nicht binnen seiner Haltezeit. Nicht als gestoppt zählen. |
| Fehler | Der Halt kam nicht an (Grund steht dabei). |
| Von Hand anhalten | Manueller Agent: niemand kann ihn per Knopf anhalten. Die Anleitung steht dabei. |
| Nicht per Knopf | ACS-Guardian: wirkt nur im Drill. Anders anhalten. |

Die Überschrift ist nur dann grün, wenn **jeder** Agent gestoppt ist; sonst: «Nicht alle Agenten
gestoppt!». Wer den Knopf drückt, kann Name und Rolle eintragen; sie stehen im Verlauf.

## Meldungen

Die App fragt alle 15 Sekunden nach, solange sie offen ist, und zeigt:

- **Drill nicht bestanden** oder **ungültig** (roter Rand), solange der Agent seither nicht neu
  gedrillt wurde. Bei einer neuen Meldung: Banner, Vibration und, wenn erlaubt, eine
  Benachrichtigung des Telefons.
- **Drill fällig** je Agent (nie gedrillt, Intervall abgelaufen, Agent geändert, letzter Drill
  nicht bestanden).
- **Not-Aus** geübt oder ausgelöst, auch von einem anderen Telefon.

«Alle gelesen» merkt sich die Meldungen auf dem Gerät.

## Grenzen des Prototyps

- **Kein Push im Hintergrund.** Meldungen kommen nur, solange die App offen ist. Ein echter Push
  braucht Web Push mit HTTPS oder APNs/FCM; das ist noch nicht gebaut.
- **Der Rechner mit `haltdrill app` muss laufen** und für das Telefon erreichbar sein.
- **Kein Wiederanlauf per Knopf:** wer angehalten hat, startet die Agenten beim Hersteller neu.
- Der Knopf wirkt nur dort, wo ein Halt-Weg ohne Mensch geht: `halt-endpunkt` und `befehl`.
- Texte der Meldungen kommen vom Server und sind deutsch; die Oberfläche selbst gibt es auf
  Deutsch und Englisch (nach der Sprache des Telefons).
- Symbol und Farben sind vorläufig und nicht von Design.

## Sicherheit

- Jede API-Anfrage braucht den Schlüssel im Kopf `Authorization: Bearer …`; er wird zeitkonstant
  verglichen. Ein Schlüssel in der Adresse (`?schluessel=`) gilt nicht.
- Der Knopf löst nur mit `{"bestaetigt": true}` aus, und nur im Modus `--scharf`. Knopfdrücke
  laufen nacheinander und landen im Verlauf, auch ein Doppeltipp.
- Der Server gibt bei Fehlern weder Pfade noch Stack-Traces aus.
- Wer den Schlüssel hat, kann die Agenten anhalten: wie ein Hausschlüssel behandeln.

## Schnittstelle

| Route | Zweck |
|---|---|
| `GET /api/status` | Betrieb, Modus, Agenten mit Bereitschaft des Knopfes, letzter Drill |
| `GET /api/meldungen` | was Aufmerksamkeit braucht (siehe oben) |
| `GET /api/not-aus` | die letzten Knopfdrücke |
| `POST /api/not-aus` | der Knopf: `{"bestaetigt": true, "agenten": ["…"], "von": "Name, Rolle"}`; `agenten` fehlt = alle |

Alle Antworten sind JSON. Die App selbst (`/`, `/app.js`, `/app.css`, Manifest, Service Worker,
Symbole) braucht keinen Schlüssel; sie enthält keine Daten.
