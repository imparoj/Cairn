# Cairn × OpenMetadata — System Check & Upgrade Report

_Prepared Nov 24, 2026. Covers the OpenMetadata `main` branch as of that day._

## 1. What OpenMetadata is (from the repository)

**OpenMetadata** (open-metadata/OpenMetadata) is an open-source data catalog and governance platform. It has about 15.9k GitHub stars, is licensed under Apache-2.0, and now describes itself as an "open context layer for data and AI."

**How it is built**

| Layer | Technology | Notes |
|---|---|---|
| Data model | ~900 JSON Schemas in `openmetadata-spec` | One schema source generates the Java, Python and TypeScript types. |
| Backend | One Java service (Dropwizard/JAX-RS) | REST API → repositories → MySQL/Postgres. Every write emits a change event and updates the search index. |
| Search | Elasticsearch / OpenSearch | Discovery, ranked results, field filters. |
| Ingestion | Python framework (`ingestion/`), run by Airflow or a CLI | 130+ connectors that push metadata through the same REST API. |
| UI | React + TypeScript SPA (~4,700 files, mostly Ant Design) | ~110 page types: table, dashboard, pipeline, glossary, data quality, incidents, insights, settings and more. |
| AI | MCP server, AI SDK, semantic search | Newer "context and memory" features for agents. |

**What it covers (the capability areas I scanned)**

- **Discovery:** search, descriptions, sample data, usage, owners, followers, votes, announcements, conversations.
- **Governance:** glossaries with term hierarchies and reviewers, classifications and tags, criticality tiers, certification, domains, data products, metrics/KPIs, lifecycle status, roles and policies.
- **Data contracts:** schema, SLA, quality and security expectations per asset. Validated automatically, with support for the open ODCS standard.
- **Quality and observability:** test suites and test cases, profiling (nulls, distinct values, min/max, row counts), freshness and volume checks. An incident manager moves failures through New → Ack → Assigned → Resolved, with severity and root cause.
- **Lineage:** table, column, pipeline, dashboard and ML lineage, with impact analysis.
- **Collaboration:** tasks (approvals, change requests), activity feeds, notifications, versioned entities with change descriptions.
- **Insights:** KPIs with targets (description, ownership and tier coverage) tracked over time.

## 2. System check: Cairn vs. OpenMetadata

✅ = present  ◐ = partial  — = absent

| Capability | OpenMetadata | Cairn before | Cairn now |
|---|---|---|---|
| Unified catalog, facets, search | ✅ | ✅ | ✅ adds criticality and certification facets, five sort orders, and **field-filter search** (`type:table tier:1 owner:marcus cls:pii cert:yes product:revenue`) |
| Business glossary | ✅ hierarchy, reviewers, synonyms, import/export | ◐ flat A–Z | ✅ **term hierarchy** (broader/narrower), **reviewers**, **CSV import/export** |
| Approval workflow | ✅ | ◐ anyone could approve | ✅ routed to reviewers, **only reviewers can decide** |
| Criticality tiers | ✅ | — | ✅ Tier 1–4 (Critical → Low), on every page and in search |
| Certification | ✅ | — | ✅ certify or revoke accepted assets; shown in catalog, search and lineage |
| Followers and votes | ✅ | — | ✅ Follow, up/down votes; a "Following" feed on Home |
| Version history | ✅ | ◐ activity log only | ✅ **versioned assets** (v0.1 → v1.0 on approval) with **word-level diffs** |
| Announcements | ✅ | — | ✅ time-bound notices on assets, on Home, and in notifications |
| Data profiling | ✅ | — | ✅ **Profile** tab: row trend, null %, distinct %, min/max, **masked samples** for sensitive columns |
| Data contracts | ✅ | — | ✅ **Contract** tab: schema, freshness, quality and security checks, live honored/breached status |
| Incident management | ✅ | ◐ "issue" tasks | ✅ **incident board** (New → Acknowledged → Investigating → Resolved), severity from tier, required root cause |
| Lineage | ✅ multi-level, column level | ◐ fixed-depth graph | ✅ **upstream/downstream depth controls**, quality and certification markers, **impact analysis** with people to notify |
| Domains and data products | ✅ | ◐ domains only | ✅ **data products**: lifecycle stage, owner, consumers, member assets, health stats |
| Governance KPIs | ✅ | ◐ static home stats | ✅ **Insights** page: 7 KPIs with editable targets, weekly trend lines, coverage by domain, stewardship |
| Suggest a change | ✅ | — | ✅ propose a definition change; the owner or steward accepts or declines with a diff |
| Notifications | ✅ | — | ✅ **bell** for approvals, incidents, announcements, comments, @mentions, contracts and reassignments |
| Recently viewed | ✅ | — | ✅ chips on Home |
| Privacy checks | ◐ | ✅ classification suggestions, ungoverned sensitive data | ✅ kept; contracts also check security |
| Connectors and ingestion | ✅ 130+ | — | — (out of scope for a browser-only app; see §5) |
| Real auth, roles, multi-user | ✅ | — | — (simulated "acting as" switcher) |
| AI / MCP context layer | ✅ | — | — (roadmap) |

**Cairn strengths worth keeping:** it's a lightweight single-page app with no installation and a calm, consistent look. Its privacy checks (classification suggestions, "sensitive data without a policy") go beyond what OpenMetadata surfaces out of the box.

## 3. Revision loops

### Loop 1: build
I rewrote `app.js` around a schema-versioned data store with a non-destructive migration, so existing workspaces upgrade in place and nothing is lost. Added:
- criticality tiers and certification
- followers, votes and a Following feed
- version history with diffs
- announcements
- profiling
- an incident board with severity and root cause
- data products
- lineage depth controls and impact analysis
- glossary hierarchy and reviewers
- the Insights page with KPI targets and daily snapshots

**Loop 1 review (browser-tested):** every route rendered and every interaction worked. The review found these gaps:
1. Anyone could approve anything.
2. There was no way to propose a change without editing directly.
3. There were no contracts.
4. People had no way to learn about events that affected them.
5. Search had no field filters.
6. The glossary couldn't be loaded in bulk.
7. A stale browser cache could serve old code after an update.

### Loop 2: revise and extend
- Reviewer-only approvals.
- Suggest-a-change tasks with diffs.
- Data contracts with continuous evaluation.
- A notification bell with event triggers.
- Field-filter search, also used by global search.
- Glossary CSV import/export.
- Recently viewed.
- Version tags on script and style links so updates always load.

**Bugs found and fixed during verification:**

| Bug | Cause | Fix |
|---|---|---|
| Contract form wouldn't submit | The number fields' step validation silently rejected "24" | Set `step="any"` on four number inputs |
| Announcement cards were mis-styled and overflowed on phones | Their CSS class `notice` clashed with the approval banner | Renamed to `k-notice` / `k-change` / `k-outage` |
| Phone layout was 438–675px wide | The grid column and fixed-width charts didn't shrink | Constrained the grid column, added `min-width: 0`, made charts responsive, let rows wrap |

**Final verification:**
- 19 pages each load with no script errors.
- At phone width (375px), all 18 pages tested fit with no sideways scroll.
- A new install upgrades straight to schema v3.

## 4. What I deliberately did not take
No code, text, schemas, icons, layouts, colors or names were copied from OpenMetadata. I studied its feature set and data model only to identify capabilities, then built each one from scratch in Cairn's own style: same teal palette, typography, card layout, sidebar and voice. Where a concept is generic industry practice (tiers, certification, incident stages, data contracts), I used Cairn's own names and structure. Examples: "Acknowledged / Investigating" stages, a "Critical / High / Medium / Low" tier scale, and "Honored / Breached" for contracts.

## 5. Recommended next steps (not built)
1. **Real backend:** API + Postgres + search index, so multiple people share one workspace. Prerequisite for 2–4.
2. **Ingestion connectors:** read schemas, row counts and query-log lineage from Postgres, Snowflake and BI tools instead of manual entry.
3. **Sign-in and roles:** SSO, with role-based permissions replacing the "acting as" switcher.
4. **Real quality execution:** run rule SQL against the warehouse instead of simulated results.
5. **Column-level lineage view** and an **AI assistant** that answers "what breaks if I change X?" using the lineage and contract data.

## Files
- `index.html`: app shell, top bar with notification bell
- `styles.css`: Cairn design system plus v2/v3 components
- `app.js`: the application (~1,600 lines, no dependencies)
- `seed.js`: fictional demo company data

---

# Part 2: From browser demo to a working platform (Dec 2, 2026)

Part 1 ended with six things Cairn still lacked compared with OpenMetadata. Part 2 builds all six in two loops. Each loop builds, reviews, fixes and then publishes this report. As in Part 1, nothing was taken from OpenMetadata: no code, schemas, text or layouts. Everything is written from scratch in Cairn's style, using only Python's standard library and plain JavaScript.

## What was built

| Gap from Part 1 | What Cairn has now | Where |
|---|---|---|
| 1. Real backend | Python server with a SQLite database. The shared workspace is stored item by item with a revision counter, so other people's changes reach every open browser within about 4 seconds. A full-text search index (ranked, prefix matching) powers global search. | `server/server.py`, `server/store.py` |
| 2. Connectors | SQLite, CSV-folder and PostgreSQL connectors, all read-only. A scan harvests tables and columns, counts rows, profiles every column and flags schema changes (dropped tables or columns notify their owners). | `server/sources.py`, Sources page |
| 3. Sign-in and roles | Email and password sign-in: PBKDF2 password hashing, HttpOnly cookies, lockout after failed attempts. Four roles (Viewer, Editor, Steward, Admin) are checked by the server on every change, and the app hides controls a role can't use. Admins manage sign-ins; there is an audit log. | Settings → Sign-ins & roles, Audit log |
| 4. Real quality checks | Rules can carry an automated check: not-null, unique, pattern, range, allowed values, freshness, row count or custom SQL. Checks run against the source and record the real number of failing rows. A "Test against the source" button previews the result before you save. | Data Quality, rule form |
| 5. Column-level lineage | Cairn reads the SQL in views and model files and works out which source columns feed each output column, with the expression used. The Columns view of a table's lineage draws this. | Lineage → Columns |
| 6. AI assistant | Ask Cairn answers "What breaks if…", "Where does … come from?", "Who owns …?" and "Is … reliable?" from lineage, contracts, rules, tiers and owners. If the Anthropic SDK and a key are present, Claude (`claude-opus-5-5`) words the answer, using only those facts. | Ask Cairn |

## Loop 1: build, review, fix

**Built:** all six capabilities above. I also added a demo data source: a fictional CRM with planted defects and a warehouse built from five SQL models. Profiles, checks and lineage therefore come from real data, not simulation.

**Tested in the browser and through the API:**
- sign-in, including a wrong password
- first-run setup
- scans of both demo databases
- live checks
- column lineage
- Ask Cairn
- a Viewer session
- a second user's edit arriving in an open browser
- optimistic-concurrency conflicts
- permission refusals
- plain-browser mode without the server
- all new pages at 375px phone width

**Problems the review found, all fixed:**

| Problem | Cause | Fix |
|---|---|---|
| 452 sales rows wrongly flagged as "in the future" | The check used the computer's local date; the data uses UTC dates | Date bounds such as `today` are now computed in UTC |
| Computed warehouse columns typed as TEXT | SQLite leaves `CREATE TABLE AS` columns untyped | When the type is missing, infer it from the data (integer, decimal, date, timestamp) |
| "Rename the email column" picked `email_normalized` | Column names were matched too loosely | Exact column-name matching first, ranked by criticality |
| Rule-form fields that should be hidden were still visible | The form's flex styling overrode the `hidden` attribute | Explicit CSS rule for hidden fields |
| Lineage links crossed over unrelated tables | Tables were placed by shortest hop distance | Layered layout: each table sits one column right of its furthest upstream parent |
| Trend charts were blank for new live rules | A sparkline needs two points | Shows "1 run so far" until there's a trend |
| The CRM source showed "0 lineage links" with no explanation | It has no views or SQL models | The scan explains where its lineage comes from |
| The sign-in page pointed to a missing README | — | Added `README.md`: how to run, demo sign-ins, roles, security notes |

**What the live checks found in the demo data:**

| Rule | Result |
|---|---|
| Email format | 97.16% (142 of 5,003 malformed) — failing |
| customer_id unique | 99.94% (3 duplicates) — failing |
| net_amount populated | 99.58% (164 of 39,089 null) — passing |
| Date of birth plausible | 99.0% (50 of 5,003 outside the range) — at threshold |
| Order date not in the future | 5 of 39,089 rows fail — passing |
| Revenue reconciles | 100% — passing |
| Freshness | 100% — passing |

The rule-form preview also caught a real fact: the CRM stores country codes in lowercase.

## Loop 2: edit, revise, upgrade

I reviewed all six capabilities again and upgraded each one.

| Area | Gap found in review | What changed |
|---|---|---|
| Backend | The catalog page ignored the server's search ranking. Searching "revenue" listed every column of `revenue_monthly` before the *Net Revenue* term. | The index weights an asset's own name and synonyms above its parent path, and an exact name match ranks first. The catalog gains a "Best match" sort. |
| Connectors | Scans only ran when someone clicked. The CSV connector had never been exercised. | Each source can scan every 15 minutes, hourly or daily. A scheduled scan also re-runs that source's quality checks. A CSV demo source (`demo/csv`, marketing exports) is now included and tested. |
| Sign-in and roles | People couldn't change their own password, and nothing warned that the published demo password was still in use. | "Change password" in the user menu: checks the current password and signs out other sessions. Users still on the demo password see a warning, and admins see how many sign-ins still use it. |
| Quality checks | Failures gave counts but no example values. A rule that recovered left its incident looking current. | Up to five failing values are recorded, and withheld for personal or sensitive columns. When a failing rule passes again, its incident shows "Passing again" and the assignee is notified. |
| Column lineage | The SQL reader couldn't follow `WITH` (CTE) queries, and the graph had no way to follow one column. | Lineage is traced through any number of chained CTEs, with the full expression chain (`ROUND(o.lifetime_net, 2) ⟵ SUM(f.net_amount)`). A new CTE model, `marts.customer_value`, exercises this. Clicking a column highlights its whole upstream and downstream path. |
| Ask Cairn | It couldn't answer privacy questions or questions about the whole workspace. | New personal-data answers: which classified columns feed an asset, whether a policy covers each one, and which columns look personal but aren't classified. Workspace-wide answers to "What is failing right now?" and "Which personal data has no policy?" |

**Tested:**

| Test | Result |
|---|---|
| Rebuild the warehouse with the new model | Detected as a new table; 47 column links |
| CSV source | Its check caught a stray `tv` channel value |
| Failure examples | Duplicate customer IDs 1494, 4627 and 4915 shown; email and birth-date examples withheld |
| Password change | Wrong password refused, short password refused, old password stops working, current session stays signed in |
| Cairn's own database as a source | Refused |
| Ask Cairn privacy and workspace-wide answers | Correct |
| Column trace | 7 links highlighted |
| Search ranking | "customer" → the *Customer* term first; "email" → `crm.customers.email` first |
| Phone width | Every new and changed page fits 375px |

**Still not done:**
- No single sign-on (SSO).
- No built-in HTTPS.
- The PostgreSQL connector is untested against a live server.
- Claude-written answers are untested, because this machine has no Anthropic SDK or key.

---

# Part 3: Hardening loop (Dec 3, 2026)

This loop doesn't add governance features. It makes Cairn dependable enough to build the next ones on.

| Area | Before | Now |
|---|---|---|
| Code layout | One 2,200-line `app.js` | 27 files in `src/`, split by area. `tools/build.py` joins them into `app.js`, and the server rebuilds it automatically when a file changes. The rebuilt file matched the original line for line. |
| Automated tests | None; everything was checked by hand | 62 tests in `tests/`. They start real servers on throwaway data and run in about 15 seconds. |
| HTTPS | Not supported | `--cert` and `--key` serve HTTPS directly (TLS 1.2+). Cookies then get the `Secure` flag and responses send HSTS. For a proxy that handles HTTPS, set `CAIRN_SECURE_COOKIES=1`. |
| Single sign-on | Passwords only | OpenID Connect with PKCE, for Okta, Entra ID, Google, Auth0 or Keycloak. People are matched to their Cairn sign-in by email. Options: create Viewer or Editor sign-ins for new people, and limit sign-in to certain email domains. |
| Public API | Internal routes only | Personal API tokens (stored hashed, revocable, using the owner's role) and a documented `/api/v1`. It covers listing, reading, creating and updating assets, lineage, search, glossary, rules, running checks and incidents. See `docs/API.md`. |

**What the tests cover:**
- the SQL lineage reader: aliases, joins, ambiguous names, comments and strings, `CREATE VIEW`, chained CTEs, every demo model
- all eight check types and their failing-value examples, plus refused write statements and the read-only source
- profiling and the CSV connector
- storage, search ranking, accounts, sessions, password changes, tokens and the rate limiter
- sign-in lockout, the CSRF header, cookie flags, first-run setup
- every role limit, certification rights, edit conflicts and the change feed
- the public API with tokens
- Ask Cairn's four kinds of answer
- SSO against a built-in mock identity provider: it checks PKCE, forged sign-in links, new people and disabled sign-ins
- HTTPS with a generated certificate
- the app build

**Problems this loop's review found, all fixed:**

| Problem | Fix |
|---|---|
| **Security:** another Cairn database could be added as a data source. Only the running server's own file was blocked, so password hashes in another workspace file could be read through profiles. The tests caught it. | Cairn now refuses any SQLite file that looks like a Cairn workspace, both when the source is added and every time it is opened. |
| The sign-ins list squeezed names down to one letter after the API-tokens panel was added beside it | Sign-ins get their own full-width row |
| At window widths around 800–1100px, every page scrolled sideways by about 100px. The top bar didn't fit beside the sidebar, and the main column could grow to fit its longest line. | The main column is constrained at every width. The search box shrinks, and the save status and your name hide on narrower windows. Checked at phone, tablet and desktop widths. |

**Also checked in the browser:**
- creating, copying and revoking an API token
- the "Sign in with Okta" button
- a clear error message when the identity provider can't be reached

**Still needs you:**
- **PostgreSQL connector:** no PostgreSQL server or Docker is installed on this machine, so the connector hasn't run against a live database.
- **Claude-written answers:** the Anthropic SDK and an API key aren't installed.

---

# Part 4: Configurable data model and workflow designer (Dec 3, 2026)

This loop closes the largest gap with Collibra. Cairn's asset types, relation types and approval flow were fixed in code. Now admins configure them in the app.

## What was built

| Capability | What it does |
|---|---|
| **Asset types** | Admins add types with a name, badge, color and group. They choose whether a type is a business asset (it then needs reviewers, goes through approval and appears in the Glossary) and whether it can have lineage. Built-in types can gain details but can't be renamed or deleted. A type can't be deleted while assets use it. |
| **Details per type** | Nine field kinds: short text, long text, number, date, single choice, multiple choice, yes/no, link and person. The create/edit form shows the right input for each. Required details block saving and block "Submit for review". The asset page formats values (links, people, dates) and flags missing required details. The Data model page counts assets with missing details. |
| **Relation types** | Custom relations with forward and reverse wording, limited to certain source and target types. The add-relation dialog offers only allowed relations and allowed targets, and the server refuses anything else. |
| **Workflows** | Multi-step approval and certification flows. Each step has a name, an assignee rule (steward, owner, reviewers, any steward, any admin or a named person), "any one" or "all must approve", and a due date. A rejected asset returns to Rejected or Candidate. An approval workflow starts on "Submit for review"; a certification workflow starts on "Request certification". |
| **Running requests** | Each request keeps a copy of its steps, so editing a workflow never disturbs requests already in progress. One task is created per assignee, with a due date and overdue warnings. People don't sign off their own request when someone else can. The asset page shows the current step, who it's waiting on and the steps ahead. A history records each decision, including an admin deciding on someone's behalf. Requesters and admins can withdraw a request. |
| **Defaults** (`defaults.js`) | Built-in types with sensible details. Pipeline and ML Model types, with demo assets: a dbt pipeline that *produces* the warehouse tables, and a churn model *trained on* customer and sales data. Three default workflows: Glossary approval, AI model review (steward → privacy officer → Data Office) and Certification. |

## Server rules
- Only admins can change types, relation types and workflows.
- Built-in types can't be deleted or renamed, and a type can't be deleted while assets use it.
- Relations must follow their type's limits.
- Accepting or certifying an asset requires a reviewer, a steward or admin, or the person who holds the open workflow task for it.
- A Viewer assigned to a workflow step can record their decision, and nothing else.

## Review findings, fixed
- An admin deciding on someone's behalf was recorded only as "approved by Priya". It now says "approved by Priya for Elena".
- The asset-types table was too wide for narrower windows. The group and flags now sit under the type's name.

## Verified
- **Automated tests:** 71 pass, 9 of them new. The new ones cover the defaults, admin-only changes, built-in protection, in-use protection, relation limits, workflow-approver rights and API creation of custom types.
- **In the browser:**
  - the full three-step AI model review
  - a two-step certification
  - a new "Data sharing approval" workflow built in the designer, with steps reordered, where "all must approve" waited for every steward and a rejection sent the asset back to Candidate
  - creating a new asset type with a required detail and a multiple-choice detail
  - relation-type filtering
- **Layout:** every new screen fits a phone screen.
- **Cleanup:** I removed my test items afterwards and returned the demo ML model to Candidate.

---

# Part 5: The front door — an ask-first home page (Dec 3, 2026)

Cairn now opens on a single question box, in the style of current AI tools, instead of a dashboard. The dashboard moved one click away, under **Overview**.

## What the first page shows
- A greeting, and one box that both **searches** and **asks**. Typing a name shows matching assets as you type; Enter on one opens it. A question plus Enter gets an answer.
- Up to four suggestions picked for the person signed in:
  - their waiting tasks
  - a failing check on something they own or follow
  - what changed in assets they follow
  - a privacy question for stewards, or a lineage question for everyone else
- A slim strip with three counts: your tasks (with how many are due soon), failing checks and active announcements. Each links to its page.
- A link to the workspace overview.

Asking turns the page into a conversation. Questions appear on the right and answers on the left, with the box pinned at the bottom; **New conversation** clears it. In conversation mode, type-ahead results open upward so they stay on screen.

## What Ask Cairn learned
| Question | Answer |
|---|---|
| "What's waiting for me?" | Your open tasks, with **Approve / Reject / Accept / Decline** buttons in the answer that work the same as on the Tasks page |
| "What changed this week?" | Changes to assets you follow (or the whole workspace if you follow nothing), grouped by asset |
| "Show me customer tables", "list PII columns", "which pipelines do we have" | A ranked search, filtered by asset type and classification |
| "and who owns it?", "is it reliable?" | Follow-ups that reuse the asset from the previous answer |
| Anything it can't place | A short guide to what you can ask |

## Also changed
- The navigation now starts with **Ask**, then **Overview**. The separate "Ask Cairn" page is folded into the front door; old links still work.
- **Settings → Your preferences → Start page** lets each person open on Ask or Overview.
- The top bar hides its search box on the front door, since the ask box does the same job.

## Review findings, fixed
- The tasks answer listed each task twice, once in the text and once as a row with buttons. The text is now a one-line summary.
- An ownership question returned the full impact analysis. It now returns only the owner, steward and followers.
- "1 people follow it" and "1 pipelines" were corrected.
- The Overview icon looked too much like Domains & Products, so it has a new one.
- In conversation mode, the type-ahead list opened off the bottom of the screen. It now opens upward.
- With the search hidden, the "+ Create" button floated in the middle of the top bar. The top bar controls now stay together on the right.
- The box's hint text was cut off on phones and has been shortened.

## Verified
- **Automated tests:** 72 pass. A new test covers the tasks, changes, search, PII-filter, follow-up, ownership and help answers. It also checks that "What's waiting for me?" returns only the signed-in person's tasks.
- **In the browser:**
  - suggestions, conversation, follow-ups and type-ahead
  - approving a real workflow step from inside an answer, which moved the step on while staying on the page; the test request was withdrawn afterwards
  - the start-page setting
  - "Ask Cairn what this affects" from an asset page
  - phone width for the front door, conversation and Overview

---

# Part 6: Production readiness, live PostgreSQL, detection and anomalies (Dec 3, 2026)

## Production readiness
- **Start without the demo.** `CAIRN_DEMO=0` skips the fictional company, the demo sign-ins and the demo sources. The first sign-in gets a clean starter workspace: one community, four domains and the default data model. In this mode, "Reset demo data" is refused.
- **`server/manage.py`:**
  - `create-admin` (the password is typed at a hidden prompt, or read from a named variable)
  - `list-accounts` and `reset-password`
  - `disable-demo`
  - `backup`, `list-backups` and `restore`. Restore refuses to run while the server is up, and first saves the current workspace.
- **Backups.** Cairn backs itself up every 24 hours using SQLite's online-backup method, which is safe while it runs, and keeps the newest 14. Interval, count and folder are configurable. Admins see backups in Settings and can click **Back up now**.
- **[docs/DEPLOY.md](../DEPLOY.md):** a deployment guide covering:
  - running as a service (systemd or launchd)
  - HTTPS through Caddy or nginx, or built in
  - step-by-step single sign-on for Okta and Entra ID
  - backups and off-machine copies
  - read-only database logins
  - upgrades
  - a pre-launch checklist
  - every environment variable

## Live PostgreSQL test
I installed PostgreSQL 16 and the `psycopg2` driver (with your OK) and loaded the demo CRM: 5,003 customers, 18,000 orders and 39,089 order lines. I added a view joining all three tables, then pointed Cairn at it.

The test found four real problems, all fixed:

| Problem | Fix |
|---|---|
| The scan failed on a true/false column: PostgreSQL has no min/max for booleans | Booleans are profiled by counts only |
| A second source with a same-named table (`crm.customers`) would have silently taken over the first source's catalog entries | A clashing name gets the database name in front (`harbor_pg.crm.customers`); both sources stay intact |
| Lineage missed a source table in PostgreSQL views, which store joins as `FROM ((a JOIN b …) JOIN c …)` | The SQL reader ignores the brackets; all three tables and their column links are found |
| **Privacy:** "Test against the source" showed real email addresses and birth dates as failing examples (full check runs already withheld them) | The preview withholds examples for personal columns too |

After the fixes, everything works against live PostgreSQL: the scan (4 tables, 25 columns), the profiles, view lineage, all 8 check types including PostgreSQL-specific SQL, and Ask Cairn.

## New: personal-data detection
Each scan checks a sample of up to 200 values per column, in memory and never stored. It looks for:
- email addresses
- payment card numbers (checksum-verified)
- IBANs (checksum-verified)
- US Social Security numbers
- phone numbers
- IP addresses
- dates of birth (from the column name together with date values)

A column is flagged when 60% or more of its sample matches. Detected-but-unclassified columns appear in several places:
- a "Looks like personal data" prompt on the column's page
- a **Detected in the data** panel on Policies & Privacy, with **Classify all** for stewards
- the Sources card
- a front-door suggestion
- Ask Cairn's privacy answers

Examples from detected columns are never shown. On the demo, detection found `email_normalized` (96.5% email addresses) and both date-of-birth columns. Tests confirm no false alarms on codes, plain numbers, dates or a card number that fails its checksum.

## New: anomaly detection
Each scan compares a table's row count, and each column's share of empty values, with the recent normal: the median of the last seven normal scans. It flags:
- rows falling by 30% or more
- rows rising by 50% or more
- empty values rising by 10 points or more

Each anomaly opens an incident for the steward, with severity from the table's tier, and notifies followers. The same problem doesn't open duplicates. When the next scan is back to normal, the incident is marked "back to normal" and its owner is told. Scans that found an anomaly are kept out of the baseline, so a recovery isn't mistaken for a jump. Tests caught that one before release.

Data contracts gained a **Volume and completeness** check, so an open anomaly on a table or its columns breaches the table's contract.

To demo it, **Sources → edw → Simulate a bad load** rebuilds the warehouse with 45% of sales rows missing and a column a third empty:
- A Critical incident: "Row count fell 45% to 21,495 (usually about 39,089)".
- A second incident: "Empty values in region rose from 0.0% to 33.3%".
- The sales contract reads **Breached**.
- **Run demo pipeline** puts the data right. Both incidents are then marked back to normal, and the contract is honored again.

## Verified
- **Automated tests:** 81 pass. The 3 live-PostgreSQL tests also pass when pointed at the test database. New tests cover the detectors, false alarms, anomaly open/no-duplicate/recover, backups and restore, and a clean non-demo start with a command-line admin.
- **README:** screenshots retaken with the new look, plus one of the detection panel.

---

# Part 7: Email and Slack alerts (Dec 5, 2026)

The worker agent (Sonnet) built this. The deep-thinker agent (Opus) reviewed it, the worker fixed the findings, and I re-verified the result in the browser.

## What it does
- **Personal email alerts.** Each person chooses in **Settings → Your preferences → Email alerts** what reaches their inbox:
  - approvals waiting for them
  - incidents on things they own or steward
  - tasks assigned to them
  - mentions
  - overdue reminders
  - outcomes of their requests
  - optionally comments, announcements, schema changes and other activity

  Delivery is immediately, a daily summary (08:00 UTC by default) or off. There is a **Send test email** button.
- **Slack channel alerts.** Admins add channels by pasting a Slack incoming-webhook link. Each channel picks its events (incidents, review requests, outcomes, schema changes, announcements) and a minimum incident severity.
- **Overdue reminders.** A workflow step or incident that passes its due date reminds the assignee once.
- **Reliable delivery.**
  - Alerts go into an outbox and are sent in the background within seconds.
  - Failures are retried at 1, 5, 15 and 60 minutes, then marked failed.
  - Admins see recent deliveries, with **Send test** for each Slack channel.
- **Preview mode.** With no mail server configured, emails are saved instead of sent, and admins can read each one in Settings. Set `CAIRN_SMTP_HOST` and the related settings (see `docs/DEPLOY.md`) to send real email.

## What the review found, and the fixes
| Finding | Fix |
|---|---|
| Any signed-in person, even a Viewer, could make Cairn email anyone with any text, post fake "certified" messages to Slack, or inflate an incident's severity | Emails from someone's action say "Sent by <name> (<email>) through Cairn." Each person is limited to 30 alert emails an hour. Slack outcome events require an Editor or above, and asset names come from the server. A Viewer's incidents count as Medium at most and say "Reported by". Announcements show who actually posted them. |
| A delivered message could be sent again if saving its "sent" status failed | Each message is claimed before sending, and success is recorded separately, so a delivered message is never retried |
| A slow mail server could stall scheduled scans and backups, and anyone could flood "Send test" | Sending happens only in the background. Test sends are limited to 5 per 10 minutes, and one mail connection is reused per batch. |
| The first start, or an import, would remind every old overdue task at once | Only tasks that became overdue in the last 48 hours get a reminder; older ones are marked silently. A task whose due date moves and is missed again is reminded again. |
| Smaller issues | Refuses to send a mail password without encryption. Doesn't follow redirects from Slack links. Rejects Slack links with ports, spaces or credentials. Fails at once on a broken Slack link. Keeps link tokens out of error messages. Prunes old delivery records. Gives a clear error for bad requests. |

The review confirmed these were already sound:
- **Slack links:** they can't be pointed anywhere but Slack, which was fuzzed against many tricks.
- **Secrets:** webhook links are masked everywhere.
- **Email headers:** email text can't add recipients.
- **Admin screens:** every one is locked to admins.
- **Stale edits:** a browser holding an out-of-date copy can't undo a reminder.

## Verified
- **Automated tests:** 130 pass, 49 of them for alerts, and 3 skip unless a live PostgreSQL database is configured.
- **In the browser:**
  - Submitting a glossary term emailed the steward within seconds, with attribution.
  - The preview opens in Settings.
  - A lookalike Slack link (`hooks.slack.com.evil.example`) is refused.
  - The Settings sections fit at phone width.
- **Not tested here:**
  - Sending through a real mail server, because none is available on this computer.
  - Posting to a real Slack workspace, which needs a webhook link from your Slack. Slack delivery was tested against a stand-in.

---

# Part 8: Teams, data access requests and bulk editing (Dec 5, 2026)

The worker agent (Sonnet) built this. The deep-thinker agent (Opus) reviewed it, the worker fixed the findings, and I re-verified the result in the browser.

## What it does
- **Teams and groups.**
  - A **Teams** page lists teams with members and leads. Stewards and admins create teams; leads manage their own team's members.
  - Assets have an **Owning team**, shown on the asset page, as a catalog filter and in search (`team:finance`).
  - Workflow steps can go to a named team or to "the asset's owning team".
  - The demo has four teams: Finance Data, Customer Data, Privacy Office and Data Platform.
- **Data access requests.**
  - Anyone, including Viewers, can choose **Request access** on a data asset and give a purpose, a level (Read, or Read and export) and a duration (30, 90 or 180 days, or no end date).
  - Requests run through the **Data access** workflow (Data model → Workflows): approval by the owner or owning team, then a privacy review only when the data holds personal or sensitive columns.
  - Each asset has an **Access** tab listing grants and pending requests. Owners, stewards and team leads can mark a grant provisioned or revoke it, and requesters can withdraw.
  - Settings shows **Your data access**. Grants expire automatically, with a reminder 7 days before.
  - Cairn records and routes the decision. Your data team still grants the actual database permission, and `GET /api/v1/access` lets a script pick up approved grants.
  - Approvers get alerts, requesters hear the outcome, Slack channels can follow access events, and Ask Cairn answers "who has access to X?".
- **Bulk editing.**
  - Editors and above get checkboxes in the catalog and an action bar: owner, steward, owning team, tier, add or remove a classification, status, add to a data product, follow, and delete (stewards only).
  - Each change shows a confirmation line first, records history on every asset, and offers **Undo** for 10 seconds.
  - `POST /api/v1/assets/bulk` does the same from scripts, up to 500 assets at a time.

## What the review found, and the fixes
| Finding | Fix |
|---|---|
| The server didn't check who an access request was routed to, so an editor could assign a request to themselves and approve it | The server works out each step's eligible approvers from the stored workflow, asset and teams, and refuses any other assignee. The requester is never an approver while anyone else is eligible. |
| Whoever approved the first step could approve the whole request, skipping the privacy review | Only the holder of the last step that runs can approve, and the server decides which steps run from the asset's own classifications |
| An approval task could be moved onto another request or reassigned by the requester | A task's request, asset, step and assignee are fixed once created. Requesters can only close their tasks by withdrawing. |
| Editors could mark any asset Accepted (an older gap, made easy by bulk editing) | Accepting an asset needs a steward, an admin or the holder of its approval task |
| Two people saving at once could get "not allowed" and lose the rest of their edits | Conflicting items are set aside first and returned as conflicts; the rest are checked and saved |
| Deleting an asset erased its access grants, so nobody would know to remove the database permission | Grants on a deleted asset are revoked with the reason "Asset deleted", the requester and owner are told, and the records stay |
| A grant could be revoked in someone else's name, and an editor could make themselves owner and provision in one save | Revokes are recorded in the actor's own name, and access-manager rights are judged on the asset as it was before the save |
| Every Viewer could see everyone's access requests and purposes | Requests are visible only to the requester, the asset's owner, steward and team, approvers, and stewards or admins |
| New installs didn't get the Data access workflow | It is seeded into every workspace, including empty ones |
| Smaller issues | Stricter input checks, unique team names, no duplicate Slack messages, decisions credited from the stored record, faster checks on large selections, a clearer Undo, and safer ids |

The review confirmed these were already sound:
- **Existing workflows:** asset approval and certification runs behave exactly as before.
- **Expiry:** only the server can expire a grant, the tick is safe to run repeatedly, and nobody can extend an approved grant.
- **Teams:** a lead can't promote themselves or rename the team.
- **Escaping:** team names, purposes and notes are escaped everywhere.

## Verified
- **Automated tests:** 204 pass (74 of them for these features), and 3 skip unless a live PostgreSQL database is configured.
- **In the browser:**
  - Grace (Viewer) requested read access to `crm.customers`. The form showed the route: owner or team approval, then privacy review because the table holds personal data.
  - Elena approved step 1, and the request moved to privacy review. Approving the whole request directly as Elena was refused.
  - Sam (Privacy Office) approved, and the grant appeared on the Access tab with an expiry date of Mar 5, 2027.
  - A bulk "Set owning team" on 2 columns showed the confirmation line, saved, and Undo restored both on the server.
  - The Teams pages, the Access tab, the catalog and Settings fit at phone width.
- **Also fixed while verifying:** a malformed save request crashed with a server error. It now gets a clear 400.
- **Not tested here:** real Slack delivery (tested against a stand-in), and the team edit and delete windows by hand (their server rules are tested).

---

# Part 9: Security audit and fixes (Dec 5, 2026)

The deep-thinker agent (Opus) audited the whole of Cairn. The worker agent (Sonnet) fixed what it found. The deep-thinker agent then reviewed the fixes and found gaps, the worker fixed those, and I re-ran the attack scripts and tested a fresh demo in the browser.

## What the audit found, and the fixes
| Finding | Fix |
|---|---|
| An Editor could read personal data through a custom SQL check's error message, which was also saved where every Viewer could see it | Check errors are generic and never contain values. Custom SQL is steward-only, read-only and time-limited. Value checks and previews on personal data need a steward, and previews are rate-limited. |
| An Editor could certify or accept an asset by creating a fake approval task, or by naming themselves reviewer | Approval and certification runs are checked on the server like access requests: steps go only to eligible people, never the submitter while someone else can approve, routing can't change during a review, and only a certification run (or an admin) certifies |
| Access-request purposes and grantees leaked through tasks and the activity feed | Access tasks are visible only to the people involved, the purpose stays on the request, and the feed says only "changed access on <asset>". Older entries were rewritten. |
| On a fresh non-demo install, any signed-in user could replace the workspace | A "workspace set up" flag replaces the "no assets yet" test. Only an admin can load a workspace, and only once. Sign-on, scans and backups work from the first day. The demo is set up by the server at startup, with no Node needed. |
| Anyone could stall the server with a malformed request, idle connections or a silent HTTPS client | Bad request sizes are refused, idle connections close after 5 seconds, connections are capped with a short queue, and the HTTPS handshake runs off the main thread with a time limit |
| Viewers could rewrite activity, comments, notifications, KPI history and version history | All are append-only or owner-only, in your own name, with dates checked |
| Editors could plant a fake sign-in link in the catalog | Fields shown in the page are validated on the server and escaped in the app, and the browser security policy is stricter |
| Removing a personal-data label or "contains" link could skip the privacy review | Both need a steward, and detected personal data counts even without a label |
| Five wrong passwords locked a person out for 5 minutes, and offices sharing one address could be locked out together | Waits grow per account, a browser that signed in before skips them, and many failures from one address only slow it down |
| Smaller issues | A backup before import and reset, separate backup rotations, sign-on tied to the browser that started it, generic connection errors for non-admins, and clear 400 errors instead of crashes |

**Changes people will notice:**
- In the demo, stewards can no longer certify directly, because a certification workflow is active; admins still can.
- Editors can't add value checks on personal data.
- Tier 4 still works.

## Verified
- **Automated tests:** 322 pass (118 of them new for this audit), and 3 skip unless a live PostgreSQL database is configured.
- **Attack scripts:** the reviewer's scripts are all refused now:
  - self-approval and self-certification;
  - wiping version history;
  - deleting "contains" links on personal data;
  - 64 idle connections;
  - 70 polling tabs;
  - a silent HTTPS client;
  - lockout by sign-in failures.
- **Fresh demo:** started with no Node on the path and Python 3.10. A Viewer signing in first landed in the full workspace (107 assets, 7 rules, 4 teams, live scans) with no console errors.
- **Not tested here:** the PostgreSQL changes, which were tested against a stand-in, not a live database.

**Known limits:**
- The guard against slow regular expressions screens patterns but can't interrupt one already running.
- The connections list still shows each source's host and user to every role.
