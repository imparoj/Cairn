# Cairn

**An open-source data catalog and governance workbench.** Cairn keeps a company's business glossary, technical metadata, lineage, data quality, contracts, policies, data products and governance KPIs in one shared workspace.

It runs on Python's standard library and plain JavaScript, so there's nothing to install. Start it and sign in to a demo company with live databases, real quality checks and column-level lineage.

![Cairn's front door: one box to ask or search](docs/screenshots/home.jpg)

| Ask Cairn: "what breaks if I change this?" | Workspace overview |
|---|---|
| ![Ask Cairn](docs/screenshots/ask-cairn.jpg) | ![Overview](docs/screenshots/overview.jpg) |

| Column-level lineage from SQL | Approval and certification workflows |
|---|---|
| ![Column lineage](docs/screenshots/column-lineage.jpg) | ![Workflows](docs/screenshots/workflows.jpg) |

| Personal data detected from the values themselves |
|---|
| ![Detected in the data](docs/screenshots/detected.jpg) |

**Start with a question.** Cairn opens on a single box. Type a name to jump straight to it, or ask something like "What breaks if I drop this column?", "What's waiting for me?" or "Show me PII columns". Answers come with buttons to approve a step, open lineage or announce a change right there. The full dashboard is one click away under Overview, and anyone can make it their start page in Settings.

**Highlights**
- **Catalog and glossary:** a searchable catalog and business glossary, with tiers, certification, owners, stewards, followers, votes and version history.
- **Connectors:** SQLite, CSV and PostgreSQL sources (tested against a live PostgreSQL 16), with schema harvesting, data profiling and scheduled scans.
- **Detection:** personal data found from the values themselves (emails, phone numbers, card numbers, IBANs, national IDs and IP addresses), plus anomaly alerts when row counts or empty values change sharply.
- **Lineage:** column-level lineage read from your SQL, including `WITH` queries, plus impact analysis.
- **Data quality:** live checks that report real failing rows, and an incident board.
- **Contracts and privacy:** data contracts, policies and privacy checks.
- **Configurable data model:** your own asset types, required details and relation types.
- **Workflows:** multi-step approval and certification, each step with assignees and due dates.
- **Teams and access requests:** teams that own assets and receive approval steps, and data access requests routed through an approval workflow, with expiry and a provisioning API.
- **Bulk editing:** select assets in the catalog and change owner, steward, team, tier, classifications or status at once, with undo.
- **Ask Cairn:** answers impact, lineage, ownership, quality and privacy questions from the catalog.
- **Security and access:** sign-in with four roles, SSO (OpenID Connect), HTTPS, an audit log and a public REST API with personal tokens.

Cairn is an independent project. It is not affiliated with Collibra or OpenMetadata.

**Running it for your team?** See [docs/DEPLOY.md](docs/DEPLOY.md). It covers starting without the demo, running as a service, HTTPS, single sign-on with Okta or Entra, backups and read-only database logins.

## Run it

```bash
python3 server/server.py
```

Then open http://localhost:8765 and sign in. On the first run, Cairn does four things:

- loads the demo catalog
- builds two demo databases (`demo/crm_prod.db`, `demo/edw.db`)
- scans both databases
- runs the first quality checks

This takes a few seconds. All you need is Python 3.9 or later; there is nothing to install.

Optional extras:

| Install | What it adds |
|---|---|
| `pip install anthropic`, then set `ANTHROPIC_API_KEY` | Claude (`claude-opus-5-5`) writes Ask Cairn's answers. It works only from facts Cairn computes from the catalog. Without the package or the key, Cairn writes the answers itself from the same facts. |
| `pip install psycopg2-binary` | The PostgreSQL connector |

Opening `index.html` directly, or from any static web server, still works. Cairn then runs on its own in the browser: data is saved locally and there's no sign-in, sources, live checks or Ask Cairn.

## Demo sign-ins

Every demo account uses the password **`harbor-demo`**. To use a different password, set `CAIRN_DEMO_PASSWORD` before the first start.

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

## What the server does

- **Shared workspace.** Everything is stored in `data/cairn.db` (SQLite).
  - Each change is saved item by item.
  - Other people's changes appear within about four seconds.
  - If two people edit the same item at once, the second save is refused rather than silently overwriting the first.
- **Alerts.** Email and Slack. Each person picks what Cairn emails them and when (immediately or a daily summary), and admins post incidents, review requests and other events to Slack channels. Without a mail server, email is saved to `data/mail-outbox/` for preview. See [docs/DEPLOY.md](docs/DEPLOY.md#alerts-email-and-slack).
- **Teams** (sidebar → Teams). Teams have members and leads, can own assets, and can receive workflow steps.
- **Data access requests.** **Request access** on a data asset sends the request through the Data access workflow. Approved grants are listed on the asset's Access tab and expire automatically. Cairn records the decision; your data team grants the database permission (`GET /api/v1/access` lists approved grants for scripts).
- **Bulk editing.** Editors tick assets in the catalog and use the action bar. Every asset's history records the change, and Undo is offered for 10 seconds.
- **Search.** Global search uses a full-text index with ranking and prefix matching. It also supports Cairn's field filters, for example `type:table tier:1 cls:pii`.
- **Sources** (sidebar → Sources). Connectors for SQLite files, folders of CSV files and PostgreSQL. A scan does the following:
  - harvests tables and columns
  - counts rows
  - profiles every column: nulls, distinct values, min/max and a few samples. Samples are withheld for sensitive columns.
  - flags schema changes, such as columns dropped from the source
  - reads column-level lineage from views and from a folder of SQL model files
  
  Sources are opened read-only. PostgreSQL passwords come from an environment variable, never from Cairn's database.
- **Live data quality.** Each rule can carry a check: not-null, unique, pattern, range, allowed values, freshness, row count, or custom SQL returning a 0–100 score.
  - "Run all checks" executes the checks against the source.
  - Each result records the real number of failing rows.
  - A rule that starts failing opens an incident.
- **Column lineage.** Open a table's Lineage tab and choose **Columns** to see how each column is derived. Hover a link to see its SQL expression.
- **Ask Cairn** (the front door). Besides impact, lineage, ownership, quality and privacy, it answers "What's waiting for me?" (with Approve and Reject buttons in the answer), "What changed this week?", "Show me customer tables" or "list PII columns", and follow-ups such as "and who owns it?". Questions like "What breaks if I drop analytics.fact_sales.net_amount?" are answered from the catalog's own records:
  - lineage
  - contracts
  - quality rules
  - tiers and certifications
  - owners
- **Data model** (sidebar → Data model; only admins can change it).
  - **Asset types:** add your own, such as Pipeline, ML Model or Data Sharing Agreement, each with a badge, color and group. Choose which details each type records: text, long text, number, date, single or multiple choice, yes/no, link or person. Any detail can be required.
  - **Built-in types:** these can gain extra details, but can't be renamed or deleted.
  - **Relation types:** each one can limit which asset types it connects. For example, a Pipeline *produces* only Tables. Both the app and the server enforce this.
  - **Defaults:** the default model lives in `defaults.js`, which the app and server share.
- **Workflows** (Data model → Workflows).
  - **What they are:** multi-step approval and certification flows. Each step goes to the asset's steward, owner or reviewers, to any steward or admin, or to named people. Choose whether any one approver or all of them must approve, and set a due date.
  - **What starts them:** submitting an asset for review starts the approval workflow for its type. Requesting certification starts the certification workflow.
  - **Rules:** requests already in progress keep the steps they started with. An admin can decide on someone's behalf, and this is recorded. Assigned approvers can record their decision even with a Viewer role, but they can't make any other change.
  - **Defaults:** Glossary approval, AI model review (steward, then privacy officer, then Data Office) and Certification.
- **Audit log.** Sign-ins, failed sign-ins, changes, refused changes, scans and checks are recorded.

### The demo warehouse

`demo/build_demo.py` creates a fictional CRM, with some realistic defects planted in it:

- malformed emails
- duplicate customer IDs
- implausible birth dates
- missing prices
- a few future-dated orders

It then builds the warehouse by running the SQL in `demo/models/`. To rebuild the warehouse and rescan it, use **Run demo pipeline** on the `edw` source; this brings the freshness checks back to current. To rebuild everything, run `python3 demo/build_demo.py`.

### HTTPS

Start the server with a certificate to serve HTTPS directly:

```bash
python3 server/server.py --host 0.0.0.0 --port 443 --cert /path/fullchain.pem --key /path/privkey.pem
```

Session cookies then carry the `Secure` flag, and every response includes `Strict-Transport-Security`. If a proxy such as nginx or a load balancer handles HTTPS instead, set `CAIRN_SECURE_COOKIES=1` so cookies are still marked secure.

### Single sign-on (OpenID Connect)

Cairn works with any OpenID Connect provider, for example Okta, Microsoft Entra ID, Google Workspace, Auth0 or Keycloak.

1. Register Cairn with your provider as a web application.
2. Set the redirect URI to `<your Cairn address>/api/sso/callback`.
3. Start the server with these environment variables:

| Variable | Value |
|---|---|
| `CAIRN_OIDC_ISSUER` | Your provider's issuer URL, e.g. `https://dev-123.okta.com` |
| `CAIRN_OIDC_CLIENT_ID`, `CAIRN_OIDC_CLIENT_SECRET` | From the app registration |
| `CAIRN_PUBLIC_URL` | The address people use, e.g. `https://cairn.example.com` |
| `CAIRN_OIDC_LABEL` | Button text, e.g. `Okta` (optional) |
| `CAIRN_OIDC_NEW_USER_ROLE` | Optional. `viewer` or `editor`, to give a sign-in to people who don't have one yet. Leave it unset to admit only existing sign-ins. |
| `CAIRN_OIDC_ALLOWED_DOMAINS` | Optional. Email domains allowed to sign in, comma-separated. |

The sign-in page then shows a "Sign in with …" button. People are matched to their Cairn sign-in by email, and their role still comes from Cairn. Password sign-in keeps working alongside SSO.

### API

Scripts can use the catalog with a personal API token (**Settings → Your API tokens**). The endpoints and examples are in [docs/API.md](docs/API.md).

### Security notes

- The server listens on `127.0.0.1` only. Use `--host` to change this, and use HTTPS when you do (see above).
- Passwords are hashed with PBKDF2-SHA256.
- Session cookies are `HttpOnly` and `SameSite=Strict`.
- Writes need an `X-Cairn` header, which blocks cross-site form posts.
- After 5 failed sign-ins, that email is locked out for 5 minutes.
- Custom SQL checks must be a single `SELECT`.
- Cairn refuses to use its own workspace database, or any other Cairn database, as a data source.
- API tokens are stored as hashes, and revoking one takes effect immediately.

## Developing

The app's code lives in `src/`, split by area: storage, views, the server client, forms, events and so on. These files share one scope and are joined into `app.js` by `tools/build.py`. The server rebuilds `app.js` automatically whenever a file in `src/` changes. Run `python3 tools/build.py` yourself only if you open `index.html` without the server.

Run the tests:

```bash
python3 -m unittest discover -s tests -t tests
```

The tests start real servers on free ports with throwaway data folders. They cover:

- the SQL lineage reader
- every quality-check type
- storage, search, accounts, sessions and API tokens
- role enforcement, edit conflicts and the change feed
- the public API, single sign-on (against a built-in mock identity provider) and HTTPS
- the app build

They need Python 3.9+. Node is needed for the end-to-end tests and openssl for the HTTPS test; tests skip themselves when either is missing.

## Files

| Path | What it is |
|---|---|
| `index.html`, `styles.css` | The app shell and styles |
| `src/` | The app's code, split by area |
| `app.js` | Built from `src/` (don't edit by hand) |
| `tools/build.py` | Builds `app.js` |
| `server/api_v1.py` | The public API (see `docs/API.md`) |
| `server/sso.py` | Single sign-on |
| `server/manage.py` | Admin commands: first admin, backups, restore, password resets |
| `docs/DEPLOY.md` | Running Cairn for a team |
| `tests/` | Automated tests |
| `seed.js` | Demo catalog for a fictional company, Harbor Outfitters |
| `defaults.js` | Default data model and workflows (shared by the app and server) |
| `server/server.py` | HTTP server, sign-in, role checks, API |
| `server/store.py` | SQLite storage, search index, accounts, sessions, audit log |
| `server/sources.py` | Connectors, scanning, profiling, SQL lineage parser, quality checks |
| `server/assistant.py` | Ask Cairn |
| `demo/` | Demo databases, SQL models and their builder |
| `data/` | The shared workspace (created on first run) |
| `FINDINGS.md` | Design notes and the upgrade report |
