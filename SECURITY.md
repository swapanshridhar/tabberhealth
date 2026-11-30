# Security

TabberHealth holds a family's health records, so security reports are welcome
and taken seriously.

## Reporting a problem

Please **don't open a public issue** for a security problem. Use GitHub's
private reporting instead: the repository's **Security** tab →
**Report a vulnerability**. Only the maintainer sees it.

Include what you can: the version or commit, what an attacker needs (an
account? which role? network access?), the steps, and what they could read or
change. **Never include real health data**: use the made-up demo family
(`tabberhealth demo`).

You'll get an answer within a week. Fixes are released as soon as they're
ready, and you're credited in the release notes unless you'd rather not be.

## Supported versions

Only the latest release gets security fixes. TabberHealth updates in place:
pull the new image and restart.

## What counts

Anything that lets someone read or change a record they weren't given, see
another person's sensitive entries, act as another account, run code in
TabberHealth or the browser, or get health data out of the server without the
admin choosing to send it (for example to a cloud AI). Problems that need
someone who already controls the server or its `/data` folder are out of
scope: whoever runs the server can read its database.

## How TabberHealth is built to be safe

- The database listens on a Unix socket inside the container only.
- Passwords are hashed with argon2; session and MCP tokens are stored only as
  hashes; secrets such as AI keys are encrypted at rest.
- Every request for a person's record checks that account's role on that
  person; "missing" and "not yours" look the same.
- Uploaded files are served as downloads unless they're PDFs or images.
- First run needs a one-time setup code from the server's log.
- Backups are encrypted with age before they leave the data folder.
