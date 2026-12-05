# Security policy

## Supported version

Security fixes go into the latest release on `main`. Older versions are not patched.

## Reporting a vulnerability

Please report it privately. Do not open a public issue.

1. Go to the repository's **Security** tab and choose **Report a vulnerability**, or open https://github.com/imparoj/Cairn/security/advisories/new.
2. Describe the problem, how to reproduce it, and what an attacker could do with it.

Cairn is maintained by one person. You can expect a first response within a week (best effort). If the report is valid, we will agree on a fix and a disclosure date with you.

## What is in scope

- Sign-in, sessions, single sign-on and API tokens
- Role checks: anything that lets a user read or change what their role should not allow
- Cross-site scripting, cross-site request forgery and injection in the server or app
- Connectors and custom SQL checks: running anything other than a read-only `SELECT`, or reaching resources they should not
- Leaks of secrets (passwords, tokens, Slack webhook URLs) through the API, audit log or error messages

Out of scope: problems that need a machine you already control, the bundled demo accounts and password on a local install, denial of service from a signed-in admin, and weaknesses in your own database or reverse proxy settings.

## Running Cairn safely

See the [security notes](docs/DEPLOY.md#security-notes) and the [checklist](docs/DEPLOY.md#9-before-you-invite-people-checklist) in the deployment guide. In short:

- Cairn listens on `127.0.0.1` only by default. If you use `--host` to expose it, put HTTPS in front.
- Change or disable the demo accounts (password `harbor-demo`) before anyone else signs in, or start without the demo.
- Give connectors read-only database logins.
