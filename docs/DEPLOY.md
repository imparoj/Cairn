# Running Cairn for real

This guide takes Cairn from the demo on your laptop to a server your team signs in to. It covers:

- starting without the demo
- running Cairn as a service
- HTTPS
- single sign-on
- backups
- connecting your databases
- upgrades

## 1. What you need

- A Linux or macOS machine with **Python 3.9 or later**. Cairn uses only Python's standard library.
- A domain name, such as `cairn.yourcompany.com`, if people will reach it from outside that machine.
- Optional extras:

| Extra | Install with |
|---|---|
| PostgreSQL sources | `pip install psycopg2-binary` |
| Claude-written answers in Ask Cairn | `pip install anthropic`, then set `ANTHROPIC_API_KEY` (or `ANTHROPIC_AUTH_TOKEN`), or run `ant auth login` as the user that runs Cairn and choose **On** in Settings → AI |

Cairn stores everything in one SQLite file (`data/cairn.db`). That comfortably serves a team of tens of people. Plan to move storage to PostgreSQL before you reach hundreds of active users.

## 2. Start without the demo

```bash
git clone https://github.com/imparoj/Cairn.git && cd Cairn
export CAIRN_DEMO=0
python3 server/manage.py create-admin --email you@yourcompany.com --name "Your Name"
python3 server/server.py
```

With `CAIRN_DEMO=0`, Cairn skips the fictional company, the six demo sign-ins and the demo sources. The first sign-in gets a clean workspace containing:

- one community, "Data Office"
- four domains: Business Glossary, Data Dictionary, Reports and Policies
- the default asset types, relation types and workflows

You can rename or replace all of these.

Add people in **Settings → Sign-ins & roles**, or from the command line:

```bash
python3 server/manage.py create-admin --email someone@yourcompany.com --name "Someone" --role editor
```

If you started with the demo by mistake, turn its sign-ins off:

```bash
python3 server/manage.py disable-demo
```

## 3. Run it as a service

**Linux (systemd).** Save this as `/etc/systemd/system/cairn.service`, adjusting the paths and user:

```ini
[Unit]
Description=Cairn data governance
After=network.target

[Service]
User=cairn
WorkingDirectory=/opt/cairn
Environment=CAIRN_DEMO=0
Environment=CAIRN_SECURE_COOKIES=1
EnvironmentFile=-/etc/cairn.env
ExecStart=/usr/bin/python3 server/server.py --host 127.0.0.1 --port 8765
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Then enable and start it:

```bash
sudo systemctl enable --now cairn
```

Put secrets in `/etc/cairn.env`, readable only by root and the `cairn` user. Examples are the SSO client secret and database password variables.

**macOS (launchd).** Create `~/Library/LaunchAgents/com.yourcompany.cairn.plist` with `ProgramArguments` set to `python3 /path/to/Cairn/server/server.py`, `WorkingDirectory` set to the Cairn folder and `KeepAlive` set to true. Then run `launchctl load` on it.

## 4. HTTPS

**Option A: a reverse proxy (recommended).** The proxy handles certificates and passes traffic to Cairn on `127.0.0.1:8765`. With [Caddy](https://caddyserver.com), a two-line `Caddyfile` gets and renews certificates automatically:

```
cairn.yourcompany.com {
    reverse_proxy 127.0.0.1:8765
}
```

With nginx, proxy `location /` to `http://127.0.0.1:8765` and pass the `Host` header.

Either way, set `CAIRN_SECURE_COOKIES=1` so sign-in cookies are only sent over HTTPS.

**Behind a proxy, tell Cairn.** Every request then reaches Cairn from the proxy's address, so the sign-in limits and connection limits would treat all your users as one client. Start Cairn with `CAIRN_TRUST_PROXY=1` and have the proxy set `X-Forwarded-For` (Caddy and nginx's `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for` do); Cairn then uses the last address in that header, the one the proxy saw. Only set it when Cairn can be reached **only** through your proxy, because anyone who can reach Cairn directly could send the header themselves. Without it Cairn ignores the header and logs a warning the first time one arrives.

Also let the proxy shield Cairn from slow clients: keep its client-facing timeouts short (for example `client_header_timeout 10s; client_body_timeout 30s;` in nginx), and let it hold the idle browser connections. Cairn closes a connection that sits idle for `CAIRN_IDLE_TIMEOUT` seconds (5 by default) and serves up to `CAIRN_MAX_THREADS` (256) connections at once; when they are all busy a new one waits up to `CAIRN_QUEUE_WAIT` seconds (5) and then gets a 503. Past `CAIRN_MAX_FRESH_PER_IP` (16) connections from one address that have sent nothing yet, the oldest silent one is dropped. Behind a proxy that last limit applies to the proxy's address, so raise it, or set it to `0` and let the proxy do the limiting.

**Option B: Cairn serves HTTPS itself.**

```bash
python3 server/server.py --host 0.0.0.0 --port 443 --cert /etc/ssl/cairn/fullchain.pem --key /etc/ssl/cairn/privkey.pem
```

Cookies are then marked secure automatically, and every response tells browsers to use HTTPS only. Binding to port 443 needs extra permission on most systems, which is one reason a proxy is simpler.

## 5. Single sign-on

Cairn works with any OpenID Connect provider, for example Okta, Microsoft Entra ID, Google Workspace, Auth0 or Keycloak. People sign in with your identity provider and are matched to their Cairn sign-in by email; their **role still comes from Cairn**. Password sign-in keeps working alongside it, for example for a break-glass admin.

For any provider: register Cairn as a web application and set the redirect URI to `<your Cairn address>/api/sso/callback`. Steps for Okta and Entra follow.

**Okta**

1. In Okta, go to **Applications → Create App Integration → OIDC → Web Application**.
2. Set the sign-in redirect URI to `https://cairn.yourcompany.com/api/sso/callback`.
3. Assign the people or groups who should use Cairn.
4. Copy the **Client ID** and **Client secret**. Your issuer is `https://<your-org>.okta.com`.

**Microsoft Entra ID**

1. In Entra, go to **App registrations → New registration**, with platform **Web** and redirect URI `https://cairn.yourcompany.com/api/sso/callback`.
2. Under **Certificates & secrets**, create a client secret.
3. Under **API permissions**, make sure `openid`, `email` and `profile` are granted.
4. Your issuer is `https://login.microsoftonline.com/<tenant-id>/v2.0`.

**Then, for any provider**, add these to `/etc/cairn.env` and restart Cairn:

```
CAIRN_PUBLIC_URL=https://cairn.yourcompany.com
CAIRN_OIDC_ISSUER=https://<your-org>.okta.com
CAIRN_OIDC_CLIENT_ID=...
CAIRN_OIDC_CLIENT_SECRET=...
CAIRN_OIDC_LABEL=Okta
# Optional:
CAIRN_OIDC_ALLOWED_DOMAINS=yourcompany.com
CAIRN_OIDC_NEW_USER_ROLE=viewer
```

| Variable | Value |
|---|---|
| `CAIRN_PUBLIC_URL` | The address people use |
| `CAIRN_OIDC_ISSUER` | Your provider's issuer URL |
| `CAIRN_OIDC_CLIENT_ID`, `CAIRN_OIDC_CLIENT_SECRET` | From the app registration |
| `CAIRN_OIDC_LABEL` | Optional. Button text; the sign-in page then shows "Sign in with …" |
| `CAIRN_OIDC_ALLOWED_DOMAINS` | Optional. Email domains allowed to sign in, comma-separated |
| `CAIRN_OIDC_NEW_USER_ROLE` | Optional. `viewer` or `editor` (see below) |

`CAIRN_OIDC_NEW_USER_ROLE` controls what happens to people without a Cairn sign-in. If you set it, they get a sign-in with that role the first time they authenticate. If you leave it unset, only people an admin has already added can sign in.

## 6. Backups

- **Automatic:** Cairn backs itself up every 24 hours into `data/backups/` and keeps the newest 14.
  - `CAIRN_BACKUP_HOURS` changes the interval; `0` turns automatic backups off.
  - `CAIRN_BACKUP_KEEP` changes how many are kept.
  - `CAIRN_BACKUP_DIR` changes the folder.
- **Safe while running:** backups use SQLite's online-backup method, so Cairn keeps running while they're taken.
- **Take one now:** use **Settings → Backups → Back up now**, or run `python3 server/manage.py backup`.
- **List them:** run `python3 server/manage.py list-backups`.
- **Restore:** stop Cairn, then run the command below. Cairn first saves the current workspace as a `before-restore` backup.

  ```bash
  python3 server/manage.py restore data/backups/<file>
  ```
- **Keep copies elsewhere.** Backups on the same disk don't protect against losing that disk. Sync `data/backups/` to object storage or another machine, for example with a nightly `rsync` or `rclone` job.

## 7. Connect your databases

Give Cairn a **read-only** login. Cairn only ever reads, but a read-only account guarantees it.

For PostgreSQL:

```sql
CREATE ROLE cairn_reader LOGIN PASSWORD '...';
GRANT CONNECT ON DATABASE analytics TO cairn_reader;
GRANT USAGE ON SCHEMA public, analytics TO cairn_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public, analytics TO cairn_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA public, analytics GRANT SELECT ON TABLES TO cairn_reader;
```

Put the password in `/etc/cairn.env` (for example `ANALYTICS_DB_PASSWORD=...`). Then add the source in **Sources → Add source**:

- Type: PostgreSQL
- Your host, port, database and user
- Schemas, for example `public, analytics`
- **Password environment variable:** `ANALYTICS_DB_PASSWORD`. Cairn never stores database passwords.

Choose a scan schedule and you're set.

What a scan does:
- **Profiles every column** and checks a sample of values for personal data, offered as one-click classifications.
- **Flags unusual changes** (rows falling by 30% or more, rising by 50% or more, or a column's empty values rising by 10 points or more) and opens an incident for the owner.
- **Reads lineage** from the source's views. For tables built by a transformation tool, point **SQL models folder** at the folder of SELECT statements, as in `demo/models/`.
- **Keeps clashing names apart.** If two sources contain a table with the same name, the second one appears in the catalog with its database name in front (for example `analytics_pg.crm.customers`).

**Testing the PostgreSQL connector.** The test suite has a live PostgreSQL test. It needs a database loaded with the demo CRM under schema `crm`; that's how it was verified against PostgreSQL 16.

```bash
CAIRN_TEST_PG=host:port:database:user python3 -m unittest discover -s tests -t tests
```

## Alerts (email and Slack)

Cairn tells people when something needs them, by email and in Slack. Nothing is sent from the request that caused it: messages are queued and a background sender delivers them within seconds, retrying a failed message after 1, 5, 15 and 60 minutes before it gives up.

**Email**

- Each person chooses what they get in **Settings → Your preferences → Email alerts**: immediately, a daily summary, or nothing, and which kinds of events count. Approvals, incidents, assignments, mentions, overdue reminders and outcomes of their own requests are on by default.
- Only people with an active sign-in and an email address can receive email.
- Set these variables to send through your mail server, then restart Cairn:

| Variable | Default | What it does |
|---|---|---|
| `CAIRN_SMTP_HOST` | none | Your mail server. Leave it unset for preview mode (below) |
| `CAIRN_SMTP_PORT` | `587` | Use `465` with `ssl`, `25` with `none` |
| `CAIRN_SMTP_SECURITY` | `starttls` | `starttls`, `ssl` or `none` |
| `CAIRN_SMTP_USER`, `CAIRN_SMTP_PASSWORD` | none | The login, if your server needs one |
| `CAIRN_MAIL_FROM` | `Cairn <cairn@localhost>` | The sender address people see |
| `CAIRN_DIGEST_HOUR` | `8` | The hour (UTC, 0 to 23) the daily summary goes out |
| `CAIRN_ALERT_RATE_PER_HOUR` | `30` | Most alert emails one person's browser actions can cause in an hour |
| `CAIRN_PUBLIC_URL` | `http://localhost:<port>` | Used for the links in every message |

- **Gmail and Microsoft 365.** Most providers want an app password rather than the account's normal password. Create one in the account's security settings, use the account's address as `CAIRN_SMTP_USER` and the app password as `CAIRN_SMTP_PASSWORD`. Typical servers are `smtp.gmail.com` and `smtp.office365.com`, both on port `587` with `starttls`. Some organisations turn app passwords off; ask your mail admin for an SMTP relay or a service account instead.
- **Preview mode.** With no `CAIRN_SMTP_HOST`, Cairn writes each email as an `.eml` file in `data/mail-outbox/` and marks it sent. Nothing leaves the machine. Admins can read these in **Settings → Slack alerts → Recent deliveries**. This is how the demo works.
- **Check it works.** **Send test email** in your preferences sends one message to your own address.

**Slack**

1. In Slack, go to **Apps → Incoming Webhooks → Add to a channel**, pick the channel and copy the webhook URL. It starts with `https://hooks.slack.com/`.
2. In Cairn, open **Settings → Slack alerts → + Add Slack channel**, paste the URL, name the channel and choose what it hears about: incidents, review requests, approvals and certifications, schema changes, announcements. For incidents you can set a minimum severity.
3. Use **Send test** to check the channel.

Only admins can add or remove channels. Cairn accepts `https://hooks.slack.com/` URLs only, never shows a saved URL again (it is masked), and keeps it out of the audit log and error messages. The audit log records `alert.sent`, `alert.failed` (the first failure and the final one) and channel changes.

## AI and your data

Settings → AI (admins) has three choices for **Use Claude**:

- **Auto** (the default): Claude is used only if `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` is set in the environment of the Cairn process. A host that merely has an `ant auth login` profile does not start sending anything.
- **On**: Cairn uses whatever credential the Anthropic SDK finds, including an `ant auth login` profile of the user that runs Cairn.
- **Off**: Cairn never calls Claude.

`CAIRN_AI=off` overrides all three and an admin can't undo it from the page.

**Features and what each sends.** Besides Ask, four features turn model output into suggestions (nothing is written until a person accepts): personal and sensitive data labels, description drafts, business term links and quality rule ideas. Each has its own switch, model and the shared budget in Settings → AI; quality rule ideas start **off**.

- Labels (`classify`) send metadata only: names, types, descriptions, profile percentages. They never send sample values, whatever *What Claude may see* says.
- Description drafts and rule ideas send metadata, plus a few sample values for non-personal columns when an admin allows samples.
- Business term links send metadata and the definitions of the glossary terms; no samples.

**Bulk runs** (stewards and admins) send many assets at once through the Message Batches API at half the standard price, and usually finish within an hour. **Batches are not covered by zero data retention: Anthropic keeps batch results for 29 days.** Use per-asset Suggest, or turn bulk runs off with `CAIRN_AI_JOBS_PER_DAY=0`, if that doesn't suit your data policy. While a run is open, the worst-case cost of every request still waiting is held against the monthly budget (shown as "held for running bulk runs"); each result is costed in the month it is settled. A run that is interrupted while being sent (Cairn stopped at that moment), or whose sending failed in a way that leaves open whether Anthropic received it (a timeout, a dropped connection or a server error), can't be found again, so it is charged at its worst case. A run Anthropic plainly refused costs nothing. Turning off AI, turning off the feature, or lowering *What Claude may see* below what a run sent cancels the run; results already finished are still settled. Import and reset cancel open runs and discard their results.

| Variable | Default | Effect |
|---|---|---|
| `CAIRN_AI_POLL_SECONDS` | `60` | Minimum seconds between checks of one bulk run (15 to 3600) |
| `CAIRN_AI_JOBS_PER_DAY` | `5` | Bulk runs one person may start in a rolling 24 hours; `0` turns bulk runs off |
| `CAIRN_AI_JOB_MAX_ITEMS` | `2000` | Assets in one bulk run (1 to 20000) |

Bulk runs need the first-party Anthropic API (not Bedrock, Vertex AI or Foundry) and a version of the `anthropic` package that has Message Batches.

**What is sent:** names, types, descriptions, classifications, lineage facts and profile percentages of the assets involved, and the question typed in Ask. **What is never sent:** row values, unless an admin switches *What Claude may see* to include sample values, and then never for columns classified PII or Sensitive, columns inside such a table, columns where personal data was detected, or columns with personal-looking names. `CAIRN_AI_EGRESS_MAX=metadata` forbids samples whatever the setting.

**Records:** every model request is recorded in the `ai_calls` table (who, which feature and model, tokens, cost, outcome, which assets; never the prompt or the answer) and shown under Settings → AI → Recent calls. The table is append-only: database triggers refuse updates and deletes, and import and reset leave it alone. Someone with shell access to the database file can still drop the triggers.

**Budget:** each call reserves its worst-case cost before it is made, so the monthly cap holds under concurrent use; the real cost is recorded afterwards. The cap can be passed by at most a few cents if a prompt turns out larger than the estimate. This works inside one Cairn process. Running two Cairn processes on one database is not supported.

## Security notes

- The server listens on `127.0.0.1` only. Use `--host` to change this, and use HTTPS when you do (see section 4).
- Passwords are hashed with PBKDF2-SHA256.
- Session cookies are `HttpOnly` and `SameSite=Strict`, and also `Secure` when Cairn serves HTTPS or `CAIRN_SECURE_COOKIES=1` is set. With HTTPS, every response includes `Strict-Transport-Security`.
- Writes need an `X-Cairn` header, which blocks cross-site form posts. API tokens don't need it (see [API.md](API.md#notes)).
- After 5 failed sign-ins on one account, each further attempt waits longer (1, 2, 4 … up to 60 seconds). A browser that has signed in to that account before skips the wait. Many failures from one address slow that address down too, without locking anyone out.
- Custom SQL checks must be a single `SELECT`, can be written only by stewards and admins, run read-only with a time limit (`CAIRN_CHECK_TIMEOUT`), and never show database values in their error messages. Value checks (patterns, ranges, allowed values) on personal or sensitive data also need a steward.
- Approval, certification and access-request steps are checked on the server: a step can only go to someone eligible for it, nobody approves their own submission while someone else can, and only a certification run (or an admin) can certify.
- Fields shown in the page are validated on the server, and the Content-Security-Policy blocks inline scripts, forms posting elsewhere and `<base>` tags.
- Activity and version history can only be added to, in your own name. Comments can be changed only by their author, and notifications only by their owner.
- Import and reset take a backup first. Manual, automatic and safety backups rotate separately.
- Cairn refuses to use its own workspace database, or any other Cairn database, as a data source.
- API tokens are stored as hashes, and revoking one takes effect immediately.
- The server checks the role on every change, and the app hides controls the role can't use. Roles are listed in the [README](../README.md#roles).

## 8. Upgrading

```bash
cd /opt/cairn && python3 server/manage.py backup && git pull && sudo systemctl restart cairn
```

Workspaces from older versions upgrade themselves on start, and nothing is deleted. The app rebuilds `app.js` from `src/` on start.

## 9. Before you invite people: checklist

- [ ] Started with `CAIRN_DEMO=0`, or ran `manage.py disable-demo`. The Settings page warns while any demo password is still in use.
- [ ] Reached only over HTTPS, with `CAIRN_SECURE_COOKIES=1` behind a proxy.
- [ ] Cairn listens on `127.0.0.1`, not on `0.0.0.0`, unless it serves HTTPS itself.
- [ ] Single sign-on configured, and a password admin kept for emergencies.
- [ ] Backups copied off the machine.
- [ ] Database sources use read-only logins, with their passwords in environment variables.
- [ ] Decide whether Claude is used (Settings → AI). By default only catalog metadata is sent, the monthly budget is $25, and each person is limited to 60 model calls an hour. Set `CAIRN_AI=off` to forbid it outright, or `CAIRN_AI_EGRESS_MAX=metadata` to forbid sample values.

## Environment variables

| Variable | Default | What it does |
|---|---|---|
| `CAIRN_DEMO` | `1` | `0` starts without the demo company, sign-ins and sources |
| `CAIRN_DATA_DIR` | `./data` | Where the workspace lives |
| `CAIRN_SECURE_COOKIES` | off | `1` marks cookies secure when a proxy handles HTTPS |
| `CAIRN_TLS_CERT`, `CAIRN_TLS_KEY` | none | The same as `--cert` / `--key` |
| `CAIRN_BACKUP_HOURS` / `_KEEP` / `_DIR` | `24` / `14` / `data/backups` | Automatic backups |
| `CAIRN_PUBLIC_URL` | none | The address people use; needed for SSO |
| `CAIRN_OIDC_*` | none | Single sign-on (see section 5) |
| `CAIRN_SMTP_HOST`, `_PORT`, `_SECURITY`, `_USER`, `_PASSWORD` | none, `587`, `starttls` | Send alert email through your mail server (see Alerts). Unset means preview mode |
| `CAIRN_MAIL_FROM` | `Cairn <cairn@localhost>` | The sender of alert email |
| `CAIRN_DIGEST_HOUR` | `8` | The hour (UTC) the daily summary email goes out |
| `CAIRN_DEMO_PASSWORD` | `harbor-demo` | Password for the demo sign-ins, set before the first start |
| `CAIRN_DEMO_AUTOSEED` | `1` | The demo workspace is loaded when the server starts (needs Node.js), so the first person to sign in, whoever they are, finds it ready. `0` leaves that to the first admin's browser |
| `CAIRN_TRUST_PROXY` | off | `1` reads the client address from `X-Forwarded-For` (only behind a proxy you control) |
| `CAIRN_MAX_THREADS`, `CAIRN_QUEUE_WAIT` | `256`, `5` | Connections served at once; seconds a new one waits for a slot before a 503 |
| `CAIRN_IDLE_TIMEOUT`, `CAIRN_REQUEST_TIMEOUT`, `CAIRN_HANDSHAKE_TIMEOUT` | `5`, `30`, `5` | Seconds a connection may idle between requests, stay silent mid-request, or take to finish a TLS handshake |
| `CAIRN_MAX_FRESH_PER_IP` | `16` | Connections per address that have not yet sent a request (`0` for no limit) |
| `CAIRN_CHECK_TIMEOUT`, `CAIRN_PREVIEW_LIMIT` | `30`, `30` | Seconds a quality check may run; check previews per person per ten minutes |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_AUTH_TOKEN` | none | Read by the Anthropic SDK. With the AI setting on **Auto** (the default), Claude is used only when one of these is set |
| `CAIRN_AI` | `auto` | `off` or `0`: AI is off whatever the settings say; shown as locked in Settings → AI |
| `CAIRN_AI_OFFLINE` | unset | `1`: never build a client; behaves as "No Anthropic credentials configured". For tests and air-gapped installs |
| `CAIRN_AI_CAP_USD` | unset | Upper bound on the monthly budget: the budget in force is the lower of this and the setting |
| `CAIRN_AI_EGRESS_MAX` | `metadata+samples` | `metadata`: sample values can never be sent |
| `CAIRN_AI_USER_LIMIT` | `60` | Model calls per person per hour (`0` for no limit) |
| `CAIRN_AI_DEV` | unset | `1`: enables the admin-only test route `POST /api/suggestions/dev` |
| `HOST`, `PORT` | `127.0.0.1`, `8765` | The same as `--host` / `--port` |
