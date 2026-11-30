# Browser tests

Playwright drives the real Docker image in Chromium and WebKit, the way a person would: by roles and labels, on a
computer and on two phones. A broken button or a broken setup screen fails a test. Only made-up people are used, and
nothing leaves the machine: the AI is a small fake one in `lib/fake-ai.ts`.

```bash
e2e/run.sh                 # everything, from nothing: npm ci, browsers, docker build, all three projects
```

Needs Docker and Node 22. Once that has run:

```bash
cd e2e
npm test                                        # builds the image, then runs everything
npx playwright test --project=iphone            # one device: desktop, android or iphone
npx playwright test tests/03-reports.spec.ts    # one journey
E2E_SKIP_BUILD=1 npx playwright test -g "scans" # the image you already built
npx playwright show-report                      # the last run; traces and screenshots of anything that failed
```

| Setting | |
|---|---|
| `E2E_SKIP_BUILD=1` | use the `tabberhealth:e2e` already built |
| `E2E_IMAGE=name` | test another image; nothing is built |
| `E2E_WORKERS=n` | spec files at once. 4 by default, 2 in CI. Each runs its own container |
| `E2E_TMP=dir` | where containers keep their data, if Docker can't share the system's temp folder |

## How it works

- **The app** is `docker build -t tabberhealth:e2e .`. Each spec file on each project starts its own fresh container
  (`lib/app.ts`), named `th-e2e-*`, on a random port bound to 127.0.0.1, with its own temp folders for `/data` and
  `/backups`, and removes them when it ends. If a run is killed, `docker ps -a --filter name=th-e2e-` shows what's left.
- **Setting up.** `01-onboarding` goes through the wizard. Other specs use `app.setUp()`, which does the same through
  the API for speed, and the UI for what they test.
- **The AI** (`lib/fake-ai.ts`) is an OpenAI-compatible server on a random port, one per spec file, reached from the
  container through `host.docker.internal`. It reads reports by the same rules every time. A test can set
  `app.ai.onAsk` to script an answer, `app.ai.delay` to slow it, and `app.ai.mode` to `silent` (Ask gets nothing),
  `down` (connections drop) or `error` (500s). `app.ai.requests` holds what it was asked.
- **Other stand-ins**, each a small server in the test on a random port, nothing beyond this computer:
  `lib/fake-receiver.ts` keeps every request sent to it, for ntfy, Home Assistant and uptime monitors, so a test says
  exactly what left; `lib/fake-oidc.ts` is an OpenID Connect provider with a sign-in page of made-up people;
  `lib/fake-wyoming.ts` is a Wyoming speech-to-text server (`TABBERHEALTH_STT_URL`) that keeps what audio it was sent.
  `13-visits` records with Chromium's fake microphone, which on a Mac still needs the system's microphone permission
  for whatever runs the tests; WebKit has no fake microphone, so on the iPhone it chooses a recording file instead. A spec
  that needs its container set up differently passes `useApp` a third argument with environment variables, as
  docs/install.md lists them, and a port chosen beforehand when one of them names the app's own address.
- **A health system** (`lib/fake-smart.ts`) is a made-up SMART on FHIR server with its own sign-in page and its own
  certificate, made for each run with the image's Python. `10-connections` and `08-layout` start the container with it
  allowed (`App.start(ai, { env, mounts, publicUrl })`); the browser signs in at `https://localhost:<port>` and the
  container reaches it at `host.docker.internal`. `lib/fake-whoop.ts` is Whoop's API the same way, for `11-whoop`: it
  lives at one address for both, as Whoop does, so `route()` passes the browser's requests for it to localhost.
- **Every test** fails on an uncaught page error, a console error, or a 5xx from the app (`lib/test.ts`). The exceptions
  are the browser's own log line for a 4xx from `/api/`, because tests check refusals on screen; and a lazy chunk or
  request cut off by the page navigating away. A test that expects a 5xx says so with `guard.allowed`.
- **No retries, with one exception.** On Linux, Chromium drops whatever a page is loading when a network link comes
  or goes, and every spec's container adds one (`net::ERR_NETWORK_CHANGED`). A test that failed with that, and only
  that, gets another go (up to two); any other failure on a retry fails at once ("it is a real flake"), and the report
  counts it as flaky either way (`lib/test.ts`).
- **Layout** (`lib/layout.ts`, `08-layout`) measures every page and the main dialogs at the device's size and again at
  320px: no sideways page scroll, nothing past the screen's edge outside a scroller, no field under 16px on a phone
  width (iPhone zooms the page otherwise), primary controls at least 40px on a touch device, main actions on screen and
  tappable, and the lowest control on the page clear of the fixed bars.
- **Files.** `fixtures/` holds the made-up reports, committed, and `fixtures/make_fixtures.py` makes them. One scan
  report is made during the run instead (`app.datedScanReport`), because a reminder only shows on Today when it's
  within 60 days, so its date has to follow today's. So are lab reports with chosen values (`app.labReport`), a
  portal's C-CDA summary (`app.ccda`), and the Health Connect, Whoop, Apple Health and IHE XDM ZIPs in
  `lib/importfiles.ts`.

## Writing a test

- Find things as people do: `getByRole`, `getByLabel`, `getByText`. Add a `data-testid` only if there's truly nothing else.
- `press()` from `lib/ui.ts` taps on a phone and clicks on a computer. `go()` gets to a section the way that device does.
- A test that finds a bug stays strict. If the fix is small, fix the app in its own commit. If it's bigger, or a product
  decision, leave the test in with `test.fixme` and a one-line reason.

## Known oddities of the browsers

- Playwright's WebKit crashes if told to navigate a page that has done `history.pushState` and then `location.reload()`,
  as signing out does. It happens on a page with no app code at all. So tests open a new page after signing out, and
  press Sign out with a click, because a tap there also loses the load event.
- Offline, in Playwright's WebKit: `context.setOffline` fails every request the page makes before the service worker
  sees it, even one the worker would answer from what it keeps, so the app can't be opened from nothing offline
  there (`12-offline-card` checks that in Chromium). In its browser contexts, which keep nothing on disk, Cache
  Storage loses its entries at a reload or navigation (the cache's name stays), and putting a Blob in IndexedDB
  never finishes. IndexedDB with plain values survives, which is where the emergency cards are kept.
- WebKit here is Playwright's build on a computer with an iPhone's screen, touch and user agent. It catches engine and
  layout problems. It isn't an iPhone: Safari's own zoom on small fields, for one, is only measured, not seen.
