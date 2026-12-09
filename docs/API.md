# Cairn API (v1)

Scripts, notebooks and other tools can read and update the catalog through a small JSON API. Every request runs as one Cairn sign-in and gets that sign-in's role, so a Viewer's token can read but not change anything.

## Authentication

1. In Cairn, open **Settings → Your API tokens → New token**, and give it a name such as "nightly dbt sync".
2. Copy the token. It starts with `cairn_` and is shown only once.
3. Send it in the `Authorization` header:

```bash
curl -H "Authorization: Bearer $CAIRN_TOKEN" http://localhost:8765/api/v1/assets?type=Table
```

Tokens stop working when they are revoked, or when their sign-in is disabled. Treat a token like a password.

## Endpoints

| Method and path | What it does | Role needed |
|---|---|---|
| `GET /api/v1` | Lists the routes | Any |
| `GET /api/v1/assets` | Lists assets. Filters: `type`, `domain`, `tier`, `classification`, `q`. Paging: `limit` (max 500), `offset`. | Any |
| `GET /api/v1/assets/{id}` | One asset with its relations and rule ids | Any |
| `POST /api/v1/assets` | Creates an asset: `name`, `type`, `domainId`, optional `description`, `owner`, `steward`. New assets start as Candidate. | Editor |
| `POST /api/v1/assets/{id}` | Updates `description`, `owner`, `steward`, `tier` (1–4 or null), `classifications` (list) and/or `attrs` (merged). Each change is recorded in the asset's history. | Editor (Viewers can't edit) |
| `GET /api/v1/assets/{id}/lineage` | Upstream and/or downstream assets with hop counts and SQL expressions. Options: `direction` (`up`, `down`, `both`), `depth` (max 50). | Any |
| `GET /api/v1/search?q=` | Ranked full-text search | Any |
| `GET /api/v1/glossary` | Business terms and KPIs | Any |
| `GET /api/v1/quality/rules` | Rules with their latest result | Any |
| `POST /api/v1/quality/run` | Runs checks against the sources. Optional body `{"rules": ["q1", …]}`. | Editor |
| `GET /api/v1/incidents` | Data incidents. Option: `status` (`Open`, `Done` or `all`). | Any |
| `POST /api/v1/assets/bulk` | Change many assets at once. Body `{"ids": [up to 500], "set": {"owner", "steward", "ownerTeam", "tier", "classifications_add": [], "classifications_remove": []}}`. Each changed asset gets a version entry like a single edit; unchanged assets are skipped. Returns a result per id (`updated`, `unchanged`, `not_found`). Other fields return 400. | Editor |
| `GET /api/v1/access` | Data access requests, for provisioning scripts. Options: `status` (for example `Approved`), `provisioned` (`true` or `false`), `asset`, `limit`, `offset`. | Steward |
| `POST /api/v1/access/{id}` | Records that the database permission was set up. Body `{"provisioned": true}`. Only approved access; the asset's owner or steward, a lead of its owning team, a steward or an admin. | Owner, steward or admin |

Errors come back as `{"error": "…"}` with status 400 (bad input), 401 (missing or revoked token), 403 (role too low) or 404 (not found).

## AI and suggestion routes

These sit under `/api`, not `/api/v1`, and accept the same bearer token (a token that accepts a suggestion acts with its owner's sign-in and role). Errors use the same `{"error": "…"}` shape.

| Method and path | What it does | Role |
|---|---|---|
| `GET /api/ai/settings` | `{settings, effective, locks, models, features, status, usage, userLimitPerHour}`. `settings.enabled` is `auto`, `on` or `off`. | Admin |
| `POST /api/ai/settings` | A partial patch: `enabled`, `egress` (`metadata` or `metadata+samples`), `monthlyCapUsd` (0 to 100000), `features: {ask\|classify\|describe\|glossary\|rules: {enabled, model}}`. Returns the settings body; 400 for an invalid value. | Admin |
| `GET /api/ai/calls?limit=100&before=<id>` | `{calls, usage}`, newest first | Admin |
| `POST /api/ai/test` | Makes one tiny request: `{ok, outcome, model, note, costUsd}` | Admin |
| `GET /api/suggestions?status=pending&asset=&feature=&limit=50&offset=0` | `{total, offset, limit, suggestions}`. `status`: `pending`, `accepted`, `rejected`, `superseded` or `all`. `feature`: `classify`, `describe`, `glossary`, `rules`, `ask`, `test` or `dev`. A rule suggestion has `field: "rule"`, `proposed: {name, dimension, threshold, check}` and a plain-text `ruleSummary`. | Editor |
| `GET /api/suggestions/count?feature=` | `{pending, capped}`; viewers get 0 | Any |
| `POST /api/ai/suggest` | Body `{"assetId", "feature": "classify"\|"describe"\|"glossary"\|"rules"}`. One synchronous call. `200 {ok, outcome, model, costUsd, created: [suggestion…], invalid, note}`; when not made, `{ok: false, outcome, note}` with `outcome` such as `disabled`, `feature_disabled`, `unavailable`, `rate_limited`, `cap_reached`, `refused` or `invalid_output`. 400 for a feature that doesn't fit the asset (rules need a scanned asset), 404, 409 if the same asset and feature is already being worked on. `created` holds only what the caller may see. | Editor |
| `POST /api/ai/jobs` | Body `{"feature": "classify"\|"describe"\|"glossary", "scope": {} \| {"domain": id} \| {"connection": id} \| {"assetIds": [id, …≤2000]}, "dryRun"?: bool}`. A dry run returns `{ok, dryRun, items, requests, estimateUsd, remainingUsd, skipped, model, samples}` and changes nothing. A start returns `202 {ok, job}`. Refusals are `200 {ok: false, outcome, note}` (`disabled`, `feature_disabled`, `unavailable`, `rate_limited`, `jobs_per_day`, `already_running`, `nothing_to_do`, `too_many_items`, `cap_reached`, `batch_error`). `rules` can't be run in bulk (400). | Steward |
| `GET /api/ai/jobs?limit=20` | `{jobs}`, newest first. A job has `id, feature, featureLabel, model, status, createdAt, createdBy, scope, items, requests, counts, reservedUsd, costUsd, suggestions, invalid, expiresAt, endedAt, note, canCancel`. `status`: `submitting`, `running`, `canceling`, `collecting`, `done`, `failed`, `canceled` or `lost`. | Steward |
| `GET /api/ai/jobs/{id}` | `{job}`; 404 | Steward |
| `POST /api/ai/jobs/{id}/cancel` | `{job}`. The person who started it, or an admin; 409 if it isn't in progress. | Steward |
| `POST /api/ai/jobs/{id}/poll` | Checks with Anthropic now; `{job}` | Admin |
| `POST /api/suggestions/decide` | Body `{"decisions": [{"id", "action": "accept"\|"reject", "value"?, "reason"?}]}` (1 to 100). Returns a `results` entry per item (`accepted`, `unchanged`, `rejected`, `stale`, `denied`, `not_found`, `already_decided`, `invalid`) and the counts. Accepting applies the change as the caller and is checked like a manual edit. | Editor |
| `POST /api/suggestions/dev` | Creates a test suggestion `{assetId, field, proposed, rationale?, confidence?}`; 404 unless the server has `CAIRN_AI_DEV=1`. Always stored with model `dev`. | Admin |

## Examples

Update a table's description and tier:

```bash
curl -X POST -H "Authorization: Bearer $CAIRN_TOKEN" -H "Content-Type: application/json" \
  -d '{"description": "One row per order line.", "tier": 1}' \
  http://localhost:8765/api/v1/assets/tb_fact
```

Find everything downstream of a column:

```bash
curl -H "Authorization: Bearer $CAIRN_TOKEN" \
  "http://localhost:8765/api/v1/assets/c_net/lineage?direction=down"
```

Run the quality checks from a scheduler and fail the job if anything fails:

```python
import json, os, urllib.request
req = urllib.request.Request('http://localhost:8765/api/v1/quality/run', data=b'{}', method='POST',
    headers={'Authorization': 'Bearer ' + os.environ['CAIRN_TOKEN'], 'Content-Type': 'application/json'})
result = json.load(urllib.request.urlopen(req))
failing = [r for r in result['results'] if r['status'] == 'fail']
raise SystemExit(f'{len(failing)} rule(s) failing' if failing else 0)
```

Provisioning script sketch: list `GET /api/v1/access?status=Approved&provisioned=false`, grant each permission in your database, then `POST /api/v1/access/{id}` with `{"provisioned": true}`. Cairn records and routes the decision; it does not grant database permissions itself.

## Notes

- The app itself uses other routes under `/api/`, such as `/api/sync` and `/api/changes`. Those may change without notice; build integrations on `/api/v1` only.
- Writes made with a token don't need the `X-Cairn` header that the app sends. That header protects cookie sessions from cross-site requests, and API tokens are never sent automatically by a browser.
- Each API change is recorded in the audit log and the asset's activity feed, under the token owner's name.
