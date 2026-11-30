# Installing TabberHealth

TabberHealth is one container. It keeps its database and documents in `/data`
and writes encrypted backups to `/backups`.

- **`/data` must be on local disk**, not a network share: the database
  inside it can be corrupted over SMB or NFS.
- **`/backups` can be a NAS folder.**

## Docker

```bash
docker run -d --name tabberhealth --restart unless-stopped -p 8080:8080 \
  -v /srv/tabberhealth/data:/data -v /mnt/nas/tabberhealth-backups:/backups \
  --add-host host.docker.internal:host-gateway \
  ghcr.io/swapanshridhar/tabberhealth:latest
```

TabberHealth prints a one-time setup code in its log, as a link:

```bash
docker logs tabberhealth 2>&1 | grep "Setup code"
```

Open that link (or `http://<server>:8080` and type the code) and follow the
setup wizard. Until setup is done, whoever has the code can become the
admin, so finish it before opening TabberHealth to anyone else.
`docker exec tabberhealth tabberhealth setup-code` shows the code again.

### Settings (environment variables, all optional)

| Variable | Default | What |
|---|---|---|
| `PUID`, `PGID` | 1000 | Owner of the files in `/data` and `/backups` (Unraid: 99 and 100) |
| `TZ` | UTC | Time zone for reminders (including the evening check-in reminder) and the nightly backup |
| `TABBERHEALTH_PUBLIC_URL` | | Your HTTPS address, e.g. `https://tabberhealth.example.com` (needed for single sign-on) |
| `TABBERHEALTH_WATCH_DIR` | | A folder to import from. Put files in `<folder>/<person name>/` |
| `TABBERHEALTH_DATABASE_URL` | embedded | Use an external Postgres instead: `postgresql+psycopg://user:pass@host/db` |
| `TABBERHEALTH_OIDC_ISSUER` | | Single sign-on: issuer URL (Authentik, Keycloak, Pocket ID, Google) |
| `TABBERHEALTH_OIDC_CLIENT_ID`, `TABBERHEALTH_OIDC_CLIENT_SECRET` | | Single sign-on client. Redirect URI: `<public url>/api/oidc/callback` |
| `TABBERHEALTH_OIDC_NAME` | Single sign-on | Button label |
| `TABBERHEALTH_OIDC_ADMIN_GROUP` | | Members of this group are household admins. Checked at every single sign-on: leaving the group stops someone being one. See below |
| `TABBERHEALTH_SETUP_CODE` | generated | The first-run setup code, if you'd rather choose it than read it from the log |
| `TABBERHEALTH_OIDC_TRUST_EMAIL` | off | `1` links a first single sign-on to an account by email even when the provider doesn't mark the email verified. Only if users can't change their own email there (Authentik: System → Settings, "Allow users to change email" off) |
| `TABBERHEALTH_HEARTBEAT_URL` | | A monitor to check in with every five minutes (Uptime Kuma push, Healthchecks.io); wins over the setting |
| `TABBERHEALTH_CONNECT_HOSTS` | | Outside hosts that connections to hospital records, Whoop, a Wyze scale or a Gmail mailbox (lab reports by email: `gmail.googleapis.com,oauth2.googleapis.com`) may reach, comma-separated. Empty: no connections. See [Connections](#connections) |
| `TABBERHEALTH_CONNECT_PRIVATE_HOSTS` | | Of those, hosts allowed to be on your own network (a test server only) |
| `TABBERHEALTH_CONNECT_CA_FILE` | | A certificate authority to trust for them as well (a test server's own) |
| `TABBERHEALTH_METRICS` | off | `1` serves `/metrics` for Prometheus, Grafana or Uptime Kuma (counts only) |
| `TABBERHEALTH_METRICS_TOKEN` | | Require this token for `/metrics` |
| `TABBERHEALTH_SOURCE_URL` | this project on GitHub | Where people using your server can get its source code (shown in Settings → About; the AGPL requires it). Point it at your copy if you change TabberHealth. On GitHub, an image built with `--build-arg TABBERHEALTH_COMMIT=<commit>` links that commit |
| `TABBERHEALTH_SCAN_IMPORT_MAX_BYTES` | 5000000000 | The most one import of scan files (a CD or DVD) may hold, in bytes. It's streamed to disk in 16 MB pieces, never held in memory; TabberHealth always leaves the last 1 GB of the disk free |
| `TABBERHEALTH_SCAN_DECODERS` | 1 | Helper processes that open scan images for the viewer at once. Each opens one image of a scan at a time, never a whole clip, and leaves after five idle minutes |
| `TABBERHEALTH_SCAN_DECODER_MEMORY_MB` | 1024 | The most memory each of those may use. The defaults suit a 4 GB server shared with everything else; an image too large for it says so instead of being shown |
| `TABBERHEALTH_AI_LOCAL_ONLY` | on | Refuses any AI address outside your network, and Ollama's cloud models, so nothing you ask leaves the house; one saved before isn't used. `0` allows a cloud AI, over https only |
| `TABBERHEALTH_OUTSIDE_HOSTS` | | Outside hosts notifications may go to, comma-separated, e.g. `ntfy.sh`, over https only. Unset, ntfy and Home Assistant must be on your network: reminders name people and their medicines |
| `TABBERHEALTH_STT_URL` | | A Wyoming speech-to-text server (faster-whisper, as Home Assistant uses) on your own network, e.g. `tcp://whisper:10300`, for "Record the visit". Unset, recording isn't offered. A recording is converted on this server (ffmpeg), sent only there, one at a time, and deleted once it's words; up to 60 minutes and 200 MB each. An address outside your network isn't used: Wyoming isn't encrypted |

With single sign-on, people still need an account first: an admin adds them
by email in Settings → People and access. There is no self sign-up. The
first sign-on is linked to that account by email only if the provider marks
the email verified (or `TABBERHEALTH_OIDC_TRUST_EMAIL=1`); after that the account
follows the sign-on identity, not the email. Authentik marks emails
unverified by default. Someone turned away comes back to the sign-in page,
which says why: not added yet, an email the provider hasn't confirmed, or
Cancel pressed at the provider.

With `TABBERHEALTH_OIDC_ADMIN_GROUP` set, the provider's group decides who is a
household admin. Each time someone signs on, they become an admin if they're in
the group and stop being one if they aren't, even if an admin made them one in
Settings. Signing in with a password doesn't change it. If the provider sends no
groups at all, nothing changes (Authentik sends them; Keycloak needs a "groups"
mapper on the client). The last admin always stays an admin, so the household
can't be left with nobody to manage it.

## Unraid

Use the template in [`deploy/unraid/tabberhealth.xml`](../deploy/unraid/tabberhealth.xml)
(Docker → Add Container → Template). Put `/data` on a cache pool or an
unassigned disk, not the array's user share.

## Proxmox

Run it in a small Debian VM or LXC with Docker: 2 vCPU, 2–4 GB RAM and a
20 GB disk is plenty without a local AI.

## HTTPS

Use HTTPS whenever TabberHealth is reached from anywhere but the server itself:
health records shouldn't cross a network unencrypted, sign-in cookies are
only marked secure over HTTPS, and phones install TabberHealth as an app properly
only from an HTTPS address, which [sharing reports to it](phone.md) and its
camera need too. Pick one:

- **Tailscale.** Run `tailscale serve --bg 8080` on the host; TabberHealth is
  then at `https://<host>.<tailnet>.ts.net` with a real certificate,
  reachable from your phones anywhere.
- **Your reverse proxy.** Caddy: `tabberhealth.example.com { reverse_proxy tabberhealth:8080 }`.
  Set `TABBERHEALTH_PUBLIC_URL` to match.

## The AI

The AI is optional. The setup wizard asks whether to connect one; choosing
**Not now** shows what you give up:

- **Ask** is off.
- Reports are read by **built-in rules only**: common tests on clear reports
  still come in by themselves, and you type in the rest.
- Lab name, doctor and report type aren't filled in for you.

Everything else works. Connect, change or turn off the AI any time in
**Settings → AI**. Pick a provider and TabberHealth shows what that one needs;
**Test** checks that it answers, how fast, whether it can call tools, and
whether it answers in the JSON shape TabberHealth asks for.

**Check this model** then tries the real jobs on made-up data with known
answers, so it is safe with any provider: it reads two generated lab reports
and a generated scan, and answers one question about a made-up record. Each
part is graded (Good, Works with limits, Not good enough, Not available) and
the result, Ready, Works with limits or Not suitable, is saved with the
settings. The setup wizard runs it straight after a successful Test.

For a sense of scale, on a Mac with Ollama: `qwen2.5:7b-instruct` copied 22
of 22 values and answered correctly (Ready); `llama3.1` 8B copied every value
but missed a report's patient name (Works with limits); `llama3.2` 3B copied
2 of 22 (Not suitable). None of these can read images, so they read scans
from OCR text. A model that can see reads the page image instead, and does
better: see [Which model](models.md).

| Provider | Where it runs | What it needs |
|---|---|---|
| **Ollama** | Your network | Nothing: TabberHealth looks for it on the usual addresses |
| **Your own server** | Your network | Address, optional key. LM Studio, llama.cpp, vLLM, LiteLLM |
| OpenAI, Anthropic, Google Gemini, Kimi (Moonshot), DeepSeek, Mistral, Groq, OpenRouter, xAI | Cloud | An API key from that company; the address is filled in |
| **Other service** (experimental) | Anywhere | Address, key, and any extra headers it asks for |

**With a cloud provider, your questions and the health values the AI looks
up leave your network.** TabberHealth says so on the settings page and in the
sidebar. Cloud providers are off unless you set `TABBERHEALTH_AI_LOCAL_ONLY=0`.

### Privacy with a cloud AI

Settings → AI → Privacy with a cloud AI decides what an AI outside your
network may see:

- **Hide who it's about** (on by default): the AI gets the question and the
  values it needs. Names (the person's and the family's), birth date (age is
  sent as "in their 40s"), labs and doctors (sent as "Lab 1", "Doctor 1"),
  contact details and record numbers stay here, and journal notes and
  document text aren't available to it. Real names are put back into the
  answer you read.
- **Reading reports**: "Read them here" (the default) never sends a report;
  the built-in rules read it. "Send the text, without identity" sends page
  text with the patient's identity, contact details, record numbers and
  doctor removed; photos and scans are never sent.
- **Ask before each question goes out** (on by default): TabberHealth shows what
  will be sent and waits for Send.

Under every answer from a cloud AI, **What was sent** shows exactly what
went out. This makes what a provider keeps much harder to tie to your
family; it isn't anonymity: the provider knows the account the key belongs
to and sees the values.

**Cloud AI for one-off questions** keeps your own AI for reports and
everyday questions, and lets you send a single question to a stronger cloud
model when you want a second opinion. In Ask, choose it for that one
question; TabberHealth always asks first, and the next question goes back to
your own AI.

Notes:
- Anthropic is reached through its OpenAI-compatible endpoint, which
  Anthropic describes as meant for trying models out.
- Providers differ in small ways (token limits, temperature, JSON mode).
  TabberHealth adjusts when a server refuses a setting, and Test records what it
  needed.
- A saved key is only ever sent to the provider and address it was entered
  for. Switching provider asks for a new one.

### Ollama next to TabberHealth

```bash
docker compose --profile llm up -d                                        # CPU
docker compose -f compose.yaml -f compose.gpu.yaml --profile llm up -d    # NVIDIA GPU
```

This starts `tabberhealth-ollama` (with `OLLAMA_NO_CLOUD=1`) and pulls
`TABBERHEALTH_OLLAMA_MODEL` once. The default is `gemma4:26b-a4b-it-qat`, a 15 GB
download that needs about 15 GB of memory. With about 11 GB, set it to `gemma4:12b`.
Neither has been measured on a CPU, where large models will be slow. The wizard
then finds it at `http://ollama:11434/v1`. An Ollama elsewhere on your
network works the same: `http://<host>:11434/v1`.

## When something goes wrong

**Settings → Health → Problems** lists what has gone wrong with the install
and what to do about it: a backup that didn't finish, an AI that couldn't be
used (reports are read with the built-in rules meanwhile), a report that
couldn't be read, reminders that couldn't be delivered, a background task
that kept failing, a nearly full disk. A problem closes by itself when things
work again; repeats are counted, not listed again. Admins also see a line on
Today, and backup, AI and disk problems are sent to ntfy or Home Assistant
when those are set up. Problems never contain health data or names.

**Download diagnostics** (same page) gives a file describing how TabberHealth is
set up and what went wrong, with no names, emails, addresses or keys, to
attach to a bug report.

**Activity** (Settings → People and access → Activity, per person) records
who changed the record, who looked at it (once a day per account), who opened
the emergency card and whose device kept a copy of it to open with no
connection, reads through other AI tools (MCP), and every question or
report sent to an AI outside the network, with whether identity was hidden.

**Reading accuracy, from your reviews** (same page) shows, for the last 90
days and by how reports were read (AI from PDF text, AI from scans, AI from
images, the built-in rules), how many reviewed values were read right, how
many someone corrected, and how many weren't values at all. It's the honest
measure on your own reports, worked out at home from the reviews.

**Last 30 days** (same page) shows reports read (by the AI, by the rules,
imported), how long reading takes, values filed and waiting, questions
answered and how many went to an AI outside the network, storage and
backups. Counts and timings only.

The container log (`docker logs tabberhealth`) is for troubleshooting and keeps
names and health values out too.

### Being told when TabberHealth is down

TabberHealth can't report its own outage, so let a monitor you already run watch
it. Settings → Notifications → **Let a monitor watch TabberHealth** takes a
check-in address (or set `TABBERHEALTH_HEARTBEAT_URL`); TabberHealth calls it every
five minutes, and the monitor alerts you when the calls stop.

- **Uptime Kuma:** add a monitor of type *Push*, with a heartbeat interval of
  15 minutes, and use its push URL. With "Also turn the monitor red when
  Health lists a problem" on, TabberHealth reports `status=down` with how many
  problems there are, so the same monitor covers both.
- **Healthchecks.io** (free, nothing to install): create a check with a
  15-minute period and use its ping URL. Problems are reported with `/fail`.

A check-in carries no data about anyone: at most a count of open problems.

There's also a plain **"is it up" check** for any monitor: `GET /api/state`
answers 200 with the version.

### Metrics for Prometheus, Grafana or Uptime Kuma

Set `TABBERHEALTH_METRICS=1` to serve the same numbers at `/metrics` in
Prometheus's format, and `TABBERHEALTH_METRICS_TOKEN` to require
`Authorization: Bearer <token>` (or `?token=`). Counts and timings only:
people, accounts, documents and values by status, documents read by AI or
rules, reading and answer times, open problems by kind, last backup, storage
and free disk. For Uptime Kuma, a keyword monitor on `/metrics?token=…`
looking for `tabberhealth_problems_open_total 0` goes down whenever Settings →
Health has a problem.

## Connections

Hospital records (SMART on FHIR, such as Epic MyChart) and Whoop can be
connected so that a person's records come in and stay up to date. This is
off unless you allow it.

- **To allow it,** list the outside hosts the server may reach in
  `TABBERHEALTH_CONNECT_HOSTS`, and set `TABBERHEALTH_PUBLIC_URL` so a
  sign-in elsewhere can come back.
- **Then,** a household admin turns each connection on in Settings →
  Connections, with the app the household registered with Epic or Whoop.

```yaml
    environment:
      TABBERHEALTH_PUBLIC_URL: https://tabberhealth.example.com
      TABBERHEALTH_CONNECT_HOSTS: api.prod.whoop.com,fhir.hospital.example.com
```

Records only come in. What leaves the server is the sign-in and requests
for the person's own records, nothing about anyone's health. Which hosts a
health system needs, and what the household registers:
[connections.md](connections.md).

## Other AI clients (MCP)

Settings → AI → Other AI clients creates a token that lets another AI tool,
such as Open WebUI or an agent, read one person's confirmed results through
TabberHealth's read-only MCP server at `https://<your tabberhealth>/mcp/`. Each token
reads that one record and nothing else, is shown once, and stops working if
your access to the record ends. It sees a household's exercise log only while
Exercise is switched on, and never its paperwork.

## Sections you can switch on

Settings → Sections has parts of TabberHealth a household may not want, each
off until a household admin switches it on, for everyone:

- **Paperwork**: insurance cards, letters from doctors, referrals, bills and
  receipts, paper prescriptions, vaccination certificates and forms, per
  person. The words on them are read on the server (Tesseract, in the image),
  only for search. They are never sent to an AI or read for lab values; a lab
  report added there by mistake can be moved to Records. An expiry date can set
  a reminder. An insurance or medical card has the dates it applied, and
  replacing one keeps the old card in its history, marked expired. The emergency
  card shows the ticked cards in force today, however many that is; anyone who
  can see the emergency card sees those, and only those who can open Paperwork
  see the history.
- **Exercise**: what someone did, the day, the minutes, and optionally the
  distance and how hard it felt, with each week's total. No targets.

Both are inside TabberHealth: nothing more to install. Switching one off hides
it everywhere, including Ask and the MCP server, and deletes nothing: switch it
on again and everything in it is back. Their files and entries are in the
nightly backups either way.

## Updating

Pull the new image and start it again (`docker compose pull && docker compose
up -d`). If the new version changes the database, TabberHealth first keeps a copy
of it in `/data/pre-update` (the last three), then makes the change in one
step: if anything fails, the change is rolled back and TabberHealth stops with a
message saying what happened, instead of starting half-updated. It won't
update at all if it can't make the copy (for example, a full disk).

To go back, run the previous version and put the copy back:

```bash
docker compose exec tabberhealth tabberhealth restore-db /data/pre-update/tabberhealth-<version>-<time>.dump
```

Releases are listed, with what changed, in [CHANGELOG.md](../CHANGELOG.md).

## Backups and restore

Settings → Backups:
1. Set a passphrase, or an age public key if you prefer keys.
2. Choose the hour.
3. Choose how many to keep.

Each night TabberHealth writes `tabberhealth-YYYYMMDD-HHMMSS.tar.age`, holding the
database and every document and paper, encrypted. The archive is built on local disk
under `/data` first (never in the backup folder), so `/data` needs free space
about the size of your documents. Scan images from CDs count: a family's
scans can soon be several GB. A passphrase backup is encrypted in memory
and is limited to about 1.5 GB; beyond that TabberHealth asks you to switch to an
age key, which is encrypted as a stream and has no limit.

To restore on a fresh install:

```bash
docker run --rm -v /srv/tabberhealth/data:/data -v /path/to/backups:/backups \
  -e TABBERHEALTH_RESTORE_PASSPHRASE='your passphrase' \
  --entrypoint /usr/local/bin/tabberhealth-restore ghcr.io/swapanshridhar/tabberhealth:latest \
  /backups/tabberhealth-20261103-030000.tar.age
```

Keep the passphrase somewhere other than TabberHealth itself.
