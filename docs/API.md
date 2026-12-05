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
