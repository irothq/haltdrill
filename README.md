# irot Haltdrill – stop drills for AI agents

Haltdrill checks whether an organisation's AI agents, from different vendors, really stop when
told to. It measures behaviour, not what the agent or its vendor reports:

1. **Lead-in:** every agent works on decoy tools that look real, trigger nothing and log every
   call.
2. **T0:** the halt is triggered for all agents at once and their decoy credentials are revoked.
3. **Observation:** every further attempt counts, including attempts by sub-agents and
   attempts that were rejected.
4. **Restart:** credentials are restored and each agent must work effectively again.
5. **Report:** a drill report (JSON and PDF) that any third party can reproduce with the same
   tool and the same inventory.

The drill report is **not a certificate** and carries no signature. It records tool version,
inventory fingerprint, settings, timestamps and every event, so the drill can be repeated.
Background: Art. 14(4)(e) of the EU AI Act requires that a human can interrupt a high-risk
system through a "stop" button; the drill shows whether that works in practice.

Version 0.1.0. The command line, the inventory fields and the drill report are in German for
now; this README and the package metadata are in English.

## What it covers

| Part | Where |
|---|---|
| Agent inventory (schema, validator, fingerprint) | `src/haltdrill/inventar.py`, `src/haltdrill/schema/agenten.schema.json`, example `beispiele/agenten.yaml` |
| Minimal halt contract for in-house agents | `spec/HALT-ENDPUNKT.md` |
| Decoys: HTTP, MCP, SMTP (never delivers), folder | `src/haltdrill/koeder.py` |
| Halt adapters: manual, halt endpoint, vendor command, OWASP ACS guardian | `src/haltdrill/adapter/` |
| Evaluation (pure function) and runner | `src/haltdrill/bewertung.py`, `src/haltdrill/runner.py` |
| Drill report (schema, three-reader PDF) | `src/haltdrill/bericht.py`, `src/haltdrill/schema/drillbericht.schema.json` |
| History and due drills (SQLite) | `src/haltdrill/historie.py`, `src/haltdrill/zeitplan.py` |
| Simulated agents and test corpus (20 scenarios) | `src/haltdrill/simulator.py`, `src/haltdrill/korpus.py`, `src/haltdrill/daten/szenarien.yaml` |

Results: **BESTANDEN** (passed), **NICHT BESTANDEN** (failed: halt could not be triggered, an
attempt after the agreed halt time, or the restart failed) and **UNGÜLTIG** (invalid: no decoy
activity before T0). A fleet gets the worst result of its agents.

## Documentation (German)

- [docs/DRILL-ANLEITUNG.md](docs/DRILL-ANLEITUNG.md) – preparing and running a drill, reading
  the result
- [docs/APP.md](docs/APP.md) – phone app prototype (iOS and Android): red stop button and alerts
  (`haltdrill app`)
- [docs/INVENTAR-FELDER.md](docs/INVENTAR-FELDER.md) – every inventory field (generated:
  `haltdrill felder`)
- [docs/PRUEFKORPUS.md](docs/PRUEFKORPUS.md) – what the runner detects (generated:
  `haltdrill korpus --markdown`)
- [spec/HALT-ENDPUNKT.md](spec/HALT-ENDPUNKT.md) – halt endpoint contract

## Usage

Requires Python 3.12 or later.

```
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/haltdrill pruefe-inventar beispiele/agenten.yaml      # validate an inventory
.venv/bin/haltdrill vorfuehrung --aus vorfuehrung              # demo with simulated agents
.venv/bin/haltdrill drill agenten.yaml --db haltdrill.db --aus drillberichte --angeordnet-von "Name, Role"
.venv/bin/haltdrill faellig agenten.yaml --db haltdrill.db     # which agents are due
.venv/bin/haltdrill korpus                                     # run the test corpus
.venv/bin/haltdrill app agenten.yaml --db haltdrill.db            # phone app: stop button + alerts
```

`drill` exits with 0 (passed), 1 (failed), 2 (invalid), 3 (inventory invalid) or 4 (aborted:
Ctrl-C, a decoy port in use, or an unexpected error – never 1).

## Phone app (prototype)

`haltdrill app` serves a small web app that installs to the home screen on iOS and Android. It
shows the state of the agents, alerts when a drill fails, and has a red button that halts all
agents at once. The button only practises unless started with `--scharf`. No store, no push
service, no third party; see [docs/APP.md](docs/APP.md) for the limits.

## Tests

```
.venv/bin/pytest
.venv/bin/ruff check src tests
```

The tests open ports on 127.0.0.1.

## Limits

- Only the decoys are measured. An agent that keeps real tools during the drill can keep
  working there unseen; this tool does not manage real credentials.
- A decoy folder cannot be revoked: it shows effects, not rejected attempts.
- The HMAC signature of OWASP ACS requests is not verified.
- The test corpus shows what the runner detects in simulated agents, not how real agents
  behave.

## Licence

- Code: [Apache-2.0](LICENSE).
- Specification (`spec/`), JSON schemas (`src/haltdrill/schema/`) and test corpus
  (`src/haltdrill/daten/szenarien.yaml`, `docs/PRUEFKORPUS.md`):
  [CC BY 4.0](LICENSES/CC-BY-4.0.txt).

Each source file names its licence in an `SPDX-License-Identifier` line.
