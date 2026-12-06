# Contributing to Cairn

Thanks for helping. Cairn is a small project run by one person, so short, focused contributions are easiest to review.

## Ways to help

- **Issues:** report a bug or suggest a feature using the templates. Say what you expected and what happened.
- **Docs:** fix a wrong or unclear sentence in the README or in `docs/`. Small edits are welcome as pull requests.
- **Code:** pick an open issue or propose a change in a new one first, so we can agree on the approach before you write it.

To report a security problem, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## Running it locally

You need Python 3.9 or later. Node is optional (some tests use it).

```bash
git clone https://github.com/imparoj/Cairn.git
cd Cairn
python3 server/server.py
```

Open http://localhost:8765. The demo sign-ins and their password are listed in the [README](README.md#demo-sign-ins).

## Project layout

| Path | What it is |
|---|---|
| `server/server.py` | HTTP server, sign-in, role checks and the API |
| `server/store.py` | SQLite storage, search index, accounts, sessions, audit log |
| `server/sources.py` | Connectors, scanning, profiling, lineage parser, quality checks |
| `server/assistant.py` | Ask Cairn |
| `server/api_v1.py` | The public REST API |
| `server/sso.py`, `server/alerts.py`, `server/access.py`, `server/manage.py` | Single sign-on, alerts, teams and access requests, admin commands |
| `src/` | The front end, split by area |
| `app.js` | Generated from `src/` and committed |
| `seed.json` | The demo workspace, generated from `src/seed.js` and committed. The server reads it with plain Python |
| `tests/` | Automated tests |
| `docs/` | Deployment, API and feature guides |

The files in `src/` share one scope and are joined in file-name order, so the number prefix sets the load order (`00-storage.js` first, `90-events.js` last). Name a new file so it loads after anything it uses at start-up.

`app.js` is generated. Never edit it by hand. After you change anything in `src/`, run:

```bash
python3 tools/build.py
```

and commit the result. This writes both `app.js` and `seed.json` (Node.js is needed to build `seed.json`; running the server needs only Python). CI runs `python3 tools/build.py --check` and fails if either is out of date.

## Running tests

```bash
cd tests && python3 -W ignore -m unittest discover -s . -t .
```

The tests start real servers on free ports with throwaway data folders. Tests that need Node or openssl skip themselves when it is missing.

The PostgreSQL test is off by default. To run it, load the demo CRM into a PostgreSQL database under schema `crm` (see [docs/DEPLOY.md](docs/DEPLOY.md)), install `psycopg2-binary`, and set:

```bash
CAIRN_TEST_PG=host:port:database:user
```

## Code style

- **Python standard library only.** Optional extras must sit behind an import guard so Cairn still runs without them. See how `server/assistant.py` guards `anthropic` and `server/sources.py` guards `psycopg2`.
- **No build tools or npm for the front end.** The only build step is `tools/build.py`.
- **Check permissions on the server.** Any new write path must be covered by `check_changes` in `server/server.py`. Hiding a button is not a permission check.
- **Escape user content.** Wrap any user-supplied text you put into HTML with `esc()` (defined in `src/20-helpers.js`).
- **UI copy:** sentence case, plain words, no exclamation marks.

## Pull requests

- Keep each pull request focused on one change.
- Add or update tests.
- Make sure CI is green. It runs on Python 3.10 and 3.13.
- Describe the user-facing change in the pull request, with a screenshot if the UI changed.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
