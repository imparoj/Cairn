<p align="center"><img src="docs/logo.svg" width="72" alt="Cairn logo"></p>
<h1 align="center">Cairn</h1>
<p align="center">
  <a href="https://github.com/imparoj/Cairn/actions/workflows/tests.yml"><img src="https://github.com/imparoj/Cairn/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-blue.svg" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/dependencies-none-brightgreen.svg" alt="No dependencies">
</p>

**Cairn is an open-source data catalog and governance workbench for data teams that need one place to find, trust and approve their data, without buying or operating a large platform.** It keeps your business glossary, technical metadata, lineage, data quality, contracts, policies, data products and governance KPIs in one shared workspace, and runs on Python's standard library with nothing to install.

![Cairn's front door: one box to ask or search](docs/screenshots/home.jpg)

## Try it in 60 seconds

```bash
git clone https://github.com/imparoj/Cairn.git
cd Cairn
python3 server/server.py
```

Open http://localhost:8765 and sign in as `priya@harbor.example` with the password `harbor-demo`. The first start builds a demo company, Harbor Outfitters, with live databases, real quality checks and column-level lineage. You need Python 3.9 or later and nothing else.

## What you can do

**Find and understand data**
- **Ask Cairn:** ask "What breaks if I drop this column?", "What's waiting for me?" or "Show me PII columns" and get answers built from the catalog, with buttons to act on them.
- **Catalog and glossary:** searchable assets and business terms, with tiers, certification, owners, stewards, followers, votes and version history.
- **Column-level lineage** read from your SQL views and model files, including `WITH` queries, with impact analysis.

**Connect and check**
- **Connectors** for SQLite, CSV folders and PostgreSQL, with schema harvesting, profiling and scheduled scans.
- **Detection:** personal data found from the values themselves (emails, phone numbers, card numbers, IBANs, US Social Security numbers, IP addresses), and alerts when row counts or empty values change sharply.
- **Live data quality checks** that report real failing rows and open incidents, plus data contracts, policies and privacy checks.

**Govern together**
- **Workflows:** multi-step approval and certification, with assignees and due dates per step, on a data model you can extend with your own asset types, details and relation types.
- **Teams and access requests:** teams own assets and receive approval steps; access requests go through a workflow, expire on their own and can be provisioned by script.
- **AI suggestions:** Claude can propose data class labels, descriptions, business term links and quality rules (never applied until a person accepts), for one asset or in a bulk run at half price; see [docs/FEATURES.md](docs/FEATURES.md#ai-suggestions).
- **Bulk editing:** change owner, steward, team, tier, classifications or status on many assets at once, with undo.
- **Email and Slack alerts:** each person chooses immediate or daily email; admins route incidents, reviews and other events to Slack channels.
- **Sign-in and audit:** four roles, single sign-on (OpenID Connect), HTTPS, an audit log and a REST API with personal tokens.

## Screenshots

| Ask Cairn: "what breaks if I change this?" | Column-level lineage from SQL |
|---|---|
| ![Ask Cairn](docs/screenshots/ask-cairn.jpg) | ![Column lineage](docs/screenshots/column-lineage.jpg) |
| **Access requests with a two-step approval** | **Bulk editing in the catalog** |
| ![Access requests](docs/screenshots/access-request.jpg) | ![Bulk editing](docs/screenshots/bulk-edit.jpg) |
| **Teams that own data** | **Personal data detected from the values** |
| ![Teams](docs/screenshots/teams.jpg) | ![Detected in the data](docs/screenshots/detected.jpg) |

More screens, and how each feature works, are in [docs/FEATURES.md](docs/FEATURES.md).

## How Cairn compares

Large enterprise catalog platforms are built for big organisations with many systems to connect. Cairn aims at small and mid-size teams that want the core of governance (catalog, glossary, lineage, quality, workflows and access requests) on their own server. It is one Python process with no third-party dependencies, one SQLite file for storage and a plain JavaScript front end, so you can read, run and change all of it.

Cairn is an independent project. It is not affiliated with Collibra or OpenMetadata.

**Status and limits**
- Storage is a single SQLite file (`data/cairn.db`) on one server. That suits a team of tens of people; it is not built for hundreds of active users.
- Connectors cover SQLite, folders of CSV files and PostgreSQL only. Lineage comes from SQL views and SQL model files, not from BI tools or orchestrators.
- Access requests record and route decisions; Cairn does not grant database permissions itself.
- Without the optional `anthropic` package and a credential (`ANTHROPIC_API_KEY`, or `ant auth login` with Settings → AI set to On), Ask Cairn writes plainer answers itself from the same catalog facts.

## Demo sign-ins

Every demo account uses the password **`harbor-demo`**. To use a different one, set `CAIRN_DEMO_PASSWORD` before the first start.

| Person | Email | Role |
|---|---|---|
| Priya Raman (CDO) | priya@harbor.example | Admin |
| Marcus Bell (Finance steward) | marcus@harbor.example | Steward |
| Elena Ortiz (Customer steward) | elena@harbor.example | Steward |
| Sam Whitaker (Privacy officer) | sam@harbor.example | Steward |
| Tom Okafor (Data engineer) | tom@harbor.example | Editor |
| Grace Lin (BI analyst) | grace@harbor.example | Viewer |

These are demo credentials for a local install. Before anyone else uses Cairn, change or disable them in **Settings → Sign-ins & roles**.

### Roles

The server checks the role on every change, and the app hides controls the role can't use.

| Role | Can do |
|---|---|
| Viewer | Browse everything, follow, vote, comment, suggest changes, report incidents, use Ask Cairn |
| Editor | Everything a Viewer can, plus create and edit assets, relations, rules, announcements and data products, and run checks and scans |
| Steward | Everything an Editor can, plus certify and delete assets, and manage contracts, KPIs, domains and communities |
| Admin | Everything, including people, sign-ins, roles, sources, import/reset and the audit log |

## Optional extras

| Install | What it adds |
|---|---|
| `pip install anthropic`, then set `ANTHROPIC_API_KEY` (or `ANTHROPIC_AUTH_TOKEN`), or run `ant auth login` as the user that runs Cairn and choose **On** in Settings → AI | Claude (`claude-opus-5-5`) writes Ask Cairn's answers, working only from facts Cairn computes from the catalog |
| `pip install psycopg2-binary` | The PostgreSQL connector |

## Running it for your team

- [docs/DEPLOY.md](docs/DEPLOY.md): starting without the demo, running as a service, HTTPS, single sign-on with Okta or Entra, backups, read-only database logins, email and Slack alerts, and security notes.
- [docs/API.md](docs/API.md): the REST API for scripts, with personal tokens from **Settings → Your API tokens**.
- [docs/FEATURES.md](docs/FEATURES.md): how each feature and the server behave, and the demo warehouse.

## Developing

The app's code lives in `src/`, split by area. Those files share one scope and are joined into `app.js` by `tools/build.py`. The server rebuilds `app.js` whenever a file in `src/` changes; run `python3 tools/build.py` yourself only if you open `index.html` without the server.

```bash
python3 -m unittest discover -s tests -t tests
```

The tests start real servers on free ports with throwaway data folders. Node is needed for the end-to-end tests and openssl for the HTTPS test; tests skip themselves when either is missing. Coverage is listed in [docs/FEATURES.md](docs/FEATURES.md#tests).

Want to help? See [CONTRIBUTING.md](CONTRIBUTING.md). To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Files

| Path | What it is |
|---|---|
| `index.html`, `styles.css` | The app shell and styles |
| `src/` | The app's code, split by area |
| `app.js` | Built from `src/` (don't edit by hand) |
| `seed.json` | The demo workspace the server loads on first run (built from `src/`; no Node needed to run it) |
| `tools/build.py` | Builds `app.js` and `seed.json` |
| `seed.js` | Demo catalog for a fictional company, Harbor Outfitters |
| `defaults.js` | Default data model and workflows (shared by the app and server) |
| `server/server.py` | HTTP server, sign-in, role checks, API |
| `server/store.py` | SQLite storage, search index, accounts, sessions, audit log |
| `server/sources.py` | Connectors, scanning, profiling, SQL lineage parser, quality checks |
| `server/assistant.py` | Ask Cairn |
| `server/api_v1.py` | The public API (see `docs/API.md`) |
| `server/sso.py` | Single sign-on |
| `server/alerts.py` | Email and Slack alerts |
| `server/access.py` | Teams and data access requests: default workflow and grant expiry |
| `server/manage.py` | Admin commands: first admin, backups, restore, password resets |
| `demo/` | Demo databases, SQL models and their builder |
| `data/` | The shared workspace (created on first run) |
| `tests/` | Automated tests |
| `docs/` | Deployment guide, API, feature guide and screenshots |
| `docs/history/` | Build history: design notes, review findings and the upgrade report |

## License

MIT. See [LICENSE](LICENSE).
