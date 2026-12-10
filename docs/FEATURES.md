# How Cairn works

This page explains what each part of Cairn does and how the server behaves. For setting Cairn up for a team, see [DEPLOY.md](DEPLOY.md). For the scripting API, see [API.md](API.md).

## First run

`python3 server/server.py` starts the server on http://localhost:8765. On the first run, Cairn does four things:

- loads the demo catalog
- builds two demo databases (`demo/crm_prod.db`, `demo/edw.db`)
- scans both databases
- runs the first quality checks

This takes a few seconds. All you need is Python 3.9 or later; there is nothing to install.

Opening `index.html` directly, or from any static web server, still works. Cairn then runs on its own in the browser: data is saved locally and there's no sign-in, sources, live checks or Ask Cairn.

## Ask Cairn

![Ask Cairn answering an impact question](screenshots/ask-cairn.jpg)

Cairn opens on a single box. Type a name to jump straight to it, or ask something like "What breaks if I drop this column?", "What's waiting for me?" or "Show me PII columns". Answers come with buttons to approve a step, open lineage or announce a change right there. The full dashboard is one click away under Overview, and anyone can make it their start page in Settings.

Besides impact, lineage, ownership, quality and privacy, Ask Cairn answers "What's waiting for me?" (with Approve and Reject buttons in the answer), "What changed this week?", "Show me customer tables" or "list PII columns", and follow-ups such as "and who owns it?". Questions like "What breaks if I drop analytics.fact_sales.net_amount?" are answered from the catalog's own records:

- lineage
- contracts
- quality rules
- tiers and certifications
- owners

With `pip install anthropic` and a credential (`ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN`, or `ant auth login` with Settings → AI set to On), Claude writes the answers. It works only from facts Cairn computes from the catalog. Without the package or a credential, Cairn writes the answers itself from the same facts. Admins can turn it off, pick the model and set a monthly budget in Settings → AI.

![Workspace overview](screenshots/overview.jpg)

## Shared workspace

- Everything is stored in `data/cairn.db` (SQLite).
- Each change is saved item by item.
- Other people's changes appear within about four seconds.
- If two people edit the same item at once, the second save is refused rather than silently overwriting the first.

## Search

Global search uses a full-text index with ranking and prefix matching. It also supports Cairn's field filters, for example `type:table tier:1 cls:pii`.

## Sources

Sidebar → Sources. Connectors for SQLite files, folders of CSV files and PostgreSQL. A scan does the following:

- harvests tables and columns
- counts rows
- profiles every column: nulls, distinct values, min/max and a few samples. Samples are withheld for sensitive columns.
- flags schema changes, such as columns dropped from the source
- reads column-level lineage from views and from a folder of SQL model files

Sources are opened read-only. PostgreSQL passwords come from an environment variable, never from Cairn's database. Scans also detect personal data and unusual changes; see [DEPLOY.md, section 7](DEPLOY.md#7-connect-your-databases).

![Personal data detected from the values themselves](screenshots/detected.jpg)

## Live data quality

Each rule can carry a check: not-null, unique, pattern, range, allowed values, freshness, row count, or custom SQL returning a 0–100 score.

- "Run all checks" executes the checks against the source.
- Each result records the real number of failing rows.
- A rule that starts failing opens an incident.
- Pattern, range and allowed-values checks on personal data (an asset classified PII or Sensitive, or inside one, or a column the check names that is) can be added or changed by stewards and admins only. So can a freshness check that reads a personal or sensitive column, since its result shows how old that column's newest value is: one on a PII or Sensitive column (or a column of a PII or Sensitive table), or one on a table that names such a column. A freshness check on a table's load time, or on a column that isn't personal data, stays open to editors.

## Column lineage

Open a table's Lineage tab and choose **Columns** to see how each column is derived. Hover a link to see its SQL expression. Lineage is read from your SQL, including `WITH` queries.

![Column-level lineage](screenshots/column-lineage.jpg)

## Data model

Sidebar → Data model; only admins can change it.

- **Asset types:** add your own, such as Pipeline, ML Model or Data Sharing Agreement, each with a badge, color and group. Choose which details each type records: text, long text, number, date, single or multiple choice, yes/no, link or person. Any detail can be required.
- **Built-in types:** these can gain extra details, but can't be renamed or deleted.
- **Relation types:** each one can limit which asset types it connects. For example, a Pipeline *produces* only Tables. Both the app and the server enforce this.
- **Defaults:** the default model lives in `defaults.js`, which the app and server share.

## Workflows

Data model → Workflows.

- **What they are:** multi-step approval and certification flows. Each step goes to the asset's steward, owner or reviewers, to any steward or admin, or to named people. Choose whether any one approver or all of them must approve, and set a due date.
- **What starts them:** submitting an asset for review starts the approval workflow for its type. Requesting certification starts the certification workflow.
- **Rules:** requests already in progress keep the steps they started with. An admin can decide on someone's behalf, and this is recorded. Assigned approvers can record their decision even with a Viewer role, but they can't make any other change.
- **Defaults:** Glossary approval, AI model review (steward, then privacy officer, then Data Office) and Certification.

![Approval and certification workflows](screenshots/workflows.jpg)

## Teams

Sidebar → Teams. Teams have members and leads, can own assets, and can receive workflow steps.

![Teams](screenshots/teams.jpg)

## Data access requests

**Request access** on a data asset sends the request through the Data access workflow. Approved grants are listed on the asset's Access tab and expire automatically. Cairn records the decision; your data team grants the database permission (`GET /api/v1/access` lists approved grants for scripts; see [API.md](API.md)).

![An asset's Access tab with a grant and a pending request](screenshots/access-request.jpg)

## Bulk editing

Editors tick assets in the catalog and use the action bar to change owner, steward, team, tier, classifications or status at once. Every asset's history records the change, and Undo is offered for 10 seconds.

![Adding a classification to three selected assets](screenshots/bulk-edit.jpg)

## Alerts

Email and Slack. Each person picks what Cairn emails them and when (immediately or a daily summary), and admins post incidents, review requests and other events to Slack channels. Without a mail server, email is saved to `data/mail-outbox/` for preview. Setup is in [DEPLOY.md](DEPLOY.md#alerts-email-and-slack).

![Email alert preferences](screenshots/alerts.jpg)

## Audit log

Sign-ins, failed sign-ins, changes, refused changes, scans and checks are recorded.

## The demo warehouse

`demo/build_demo.py` creates a fictional CRM, with some realistic defects planted in it:

- malformed emails
- duplicate customer IDs
- implausible birth dates
- missing prices
- a few future-dated orders

It then builds the warehouse by running the SQL in `demo/models/`. To rebuild the warehouse and rescan it, use **Run demo pipeline** on the `edw` source; this brings the freshness checks back to current. To rebuild everything, run `python3 demo/build_demo.py`.

## AI settings and usage

Admins find **Settings → AI**. It shows whether Claude is available on the server and lets you choose Auto, On or Off, what Claude may see (catalog metadata only, or metadata plus a few sample values that are never taken from personal or sensitive data), a monthly budget in dollars, and which model each feature uses. A usage line shows this month's spend, and **Recent calls** lists the last requests with person, model, tokens, cost and outcome. **Test connection** makes one tiny request. Each person is limited to 60 model calls an hour; past that, Ask answers on its own. Values forced by the server's environment show as locked.

## AI suggestions

A suggestion is a change Claude proposed: a description, one added classification, a link to a business term, or a new quality rule. Suggestions sit in **AI suggestions** (Editor and above). A person sees a pending suggestion only if they could make that edit themselves. Viewers don't see the inbox.

- **Accept** applies the change in your name, with your permissions, exactly as if you had typed it; it shows in the asset's history under you.
- **Edit…** lets you change the value, then accepts your version.
- **Reject** keeps the catalog as it is. Accept or reject one at a time, or select many (up to 100) and decide together; accepting more than five at once writes one summary entry in the activity feed.
- A suggestion whose target changed since it was made (someone edited the description, the label is already there, the asset is gone) is set aside and never applied.
- Decided suggestions are kept and can't be changed. Stewards and admins see all of them; others see the ones they decided. Replacing the workspace (import or reset) sets pending ones aside.

**What creates suggestions.** Only server code does, from four features:

- **Data class labels**: PII, Sensitive, Confidential or Financial (never Public), on columns. Sends no sample values.
- **Description drafts** for tables and columns with no description or only the scanner's placeholder.
- **Business term links**: which glossary term a table, column or report represents.
- **Quality rule ideas** (off until an admin turns them on): not null, unique, pattern, range, allowed values, freshness or row count on a scanned column or table; never custom SQL. **Accepting a rule doesn't run it**: it is added with no results, and a check run evaluates it. A value check on personal data, or a freshness check on a personal column, still needs a steward.

| | Viewer | Editor | Steward | Admin |
|---|---|---|---|---|
| Suggest on one asset (the asset's More menu) | no | yes | yes | yes |
| Start a bulk run (**Run on many assets…** in the inbox) or see runs | no | no | yes | yes |
| Cancel a bulk run | no | no | your own | any |
| Check a run now; change AI settings | no | no | no | yes |

Suggest on one asset waits for the answer. A bulk run goes through the Message Batches API at half price in the background, usually within an hour; the **Bulk runs** card under the inbox shows progress, cost and what was made, and you can cancel it. Bulk runs skip assets that already have a waiting suggestion, and a value someone rejected isn't proposed again (a rejected description draft is not redrafted for an unchanged description for 30 days). Rule ideas are per asset only. The inbox can be filtered by kind.

For testing, with `CAIRN_AI_DEV=1` an admin can also `POST /api/suggestions/dev`; the result is labelled "Test suggestion".

## Tests

The tests start real servers on free ports with throwaway data folders. They cover:

- the SQL lineage reader
- every quality-check type
- storage, search, accounts, sessions and API tokens
- role enforcement, edit conflicts and the change feed
- the public API, single sign-on (against a built-in mock identity provider) and HTTPS
- the data model, teams, access requests, bulk editing and alerts
- the app build
- the PostgreSQL connector, when `CAIRN_TEST_PG` points at a live database (see [DEPLOY.md](DEPLOY.md#7-connect-your-databases))

They need Python 3.9+. Node is needed for the end-to-end tests and openssl for the HTTPS test; tests skip themselves when either is missing.

The `evals/` folder holds scoring sets for AI features. It calls the real API, so it is never run in CI; see `evals/README.md`.
