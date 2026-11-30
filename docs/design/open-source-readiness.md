# Open source readiness

What has to change before TabberHealth is offered to other households. A running list: add to it whenever setting
something up is harder than it should be.

**The bar:** someone who has never heard of FHIR, OAuth or Docker can get their family's records in without help. If a
step needs a developer account, a secret or a terminal, it counts as a failure unless there's no other way.

Family use comes first. None of this should start until TabberHealth is in real use at home.

## Connecting a hospital

### What a household has to do today

1. Create a developer account at Epic, on a form written for companies, and accept terms that make them answerable
   for the app, including indemnifying Epic.
2. Register an app: audience, automatic distribution, about 100 permissions to choose from, redirect address, client
   type, refresh-token options, FHIR ID scheme, SMART version, and a public-facing terms page.
3. Mark it Ready for Production, after which almost nothing can be changed.
4. For each hospital: activate non-production, activate production, generate and store a secret, wait up to 12 hours.
5. On the server: name the hospital's host in `TABBERHEALTH_CONNECT_HOSTS`, restart, and open any firewall in front.
6. In TabberHealth: enter the client ID and the hospital's secret, then connect.

No ordinary family will do this. It stays as the advanced route for people who want their own registration.

### Proposed: one project registration, credentials per install

The project registers one app, and each install gets credentials of its own through dynamic client registration, which
Epic documents for native and browser-based apps. A person would search for their hospital, sign in, and be done: no Epic
account, no secrets, no per-hospital activation.

**To find out first, on Epic's sandbox, before any other work on this:**

- Does Epic accept dynamic clients for a server a household runs itself? Its documentation describes phones, desktop
  apps and single-page apps.
- Does an app using them qualify for automatic distribution? The criteria allow an app with no refresh tokens, and
  dynamic clients renew with a signed token instead, but this needs confirming.
- How long does access last, and what does the person see when it ends?
- The existing household app can't be converted. This needs a new registration, because "Can Register Dynamic Clients"
  is off once an app is a confidential client.

**What it would need:**

- **Someone to hold the registration.** A legal entity, because the indemnity then covers every install, not one family.
  Decide this with a lawyer before registering.
- **A fixed redirect address.** Epic matches redirect addresses exactly, and every home has a different one. A static
  page at a project address would forward the browser to the install named in OAuth's `state`. It sees only a one-time
  code, which is useless without the install's PKCE verifier, and it must not log query strings. No records pass
  through it. Check this doesn't weaken the rule that no outside service sits in the data path.
- **A public terms page and a public privacy page,** written for any household rather than one.
- **Key generation and storage** per install, per hospital, sealed like the other secrets.

### Other routes

| Route | Verdict |
|---|---|
| Commercial data aggregators | No. Simplest for users, but a company sits in the data path. |
| Bring your own Epic registration | Keep, as the advanced route. Built. |
| A file from the patient portal | Keep, and keep it excellent. It needs no setup, so most people will start here. |
| Vendors other than Epic | US certified systems must offer a patient API. Each vendor has its own signup. Add them by demand. |
| National exchange (TEFCA individual access) | Watch. May eventually replace per-hospital connections. |
| Quest and Labcorp | No self-serve patient API found. Today it's PDFs, or their link into Apple Health and the export ZIP. Make that path obvious. |

### Smaller things to fix

- **The hospital list.** Epic's terms allow keeping a copy and sharing it only by linking, so it can't ship with the app.
  Each install should fetch its own at first run and refresh it, instead of an operator doing that by hand. Epic's
  User-access Brands Bundle has names and logos made for this, and may read better than the endpoint list.
- **Allowed hosts.** Every new hospital means editing a setting and restarting. Consider a setting that allows every
  hospital in the list, with an admin turning each on in the app.
- **Firewalls by IP address** go stale when a hospital's address changes. Document a filter by host name for people who
  want outbound limits.
- **Finding the right hospital.** Search names only, and portals often have their own brand. Add portal names and
  aliases where a source gives them.
- **Practice groups inside a big system.** A specialist may be on a hospital's Epic. The search should help people
  realise they may already be connected.
- **Access running out.** Warn before a connection expires instead of only showing Disconnected afterwards, and explain
  on the consent step that the longest period saves repeated sign-ins.
- **Long record IDs.** `connection_item.ref` is cut at 200 characters, so two very long IDs could collide. Hash long IDs
  or widen the column. The 64-character setting at Epic avoids it for this household's app, but not for every source.
- **Data permitted but not fetched yet:** medicines, visits, surgeries, clinical notes, implants, care team, insurance,
  social history and assessments. Each needs a review step before it's trusted. Outside Record data hasn't been tested
  against a real hospital.

## Accounts and access

- **First-run setup code.** Getting it needs `docker exec` on the right machine. It's easy to run it against the wrong
  container and be told the app is "already set up". Print it in the install output, and say which install answered.
- **Starting over.** There's no supported way to reset an install. It took moving the data folder by hand.
- **Adults in the family.** Each adult should connect their own records with their own sign-in. Make the difference
  between that and a parent or carer's proxy access plain on the connect step.
- **Sensitive fields.** Anything that shouldn't be visible household-wide, such as sexual orientation or pregnancy, must
  be private to that person by default before it's ever fetched.
- **Sign-in choices.** Single sign-on is for people who already run an identity provider, and shouldn't appear as a step
  for anyone else.

## Installing and running

- A domain, HTTPS and DNS are the hardest part for most people. Offer one tested path that needs none of the background.
- The local AI needs a capable machine. Be plain about what works without one: everything except reading unstructured
  reports and Ask.
- Backups, upgrades and restoring must work without a terminal.
- Reaching the app away from home needs one recommended answer that doesn't expose it to the internet.
- Outbound blocking on the home server is a real protection, but it's manual. Decide what a default install does.

## Making it intuitive

- People say "integrations". The page says "Connections". Make both words find it, in the search bar too.
- Connections sit in Settings, where few people look. Offer them where the need arises: the first-run screen, the upload
  sheet, and an empty Labs page.
- Never show Epic, FHIR, SMART or OAuth to someone who isn't setting up a server, unless it helps them find something.
- Each error should say what happened and what to do next, including "your hospital hasn't enabled this yet".
- A connection's state has to be readable at a glance: Connected, Stale, Disconnected, Waiting for you, and since when.
- Try the whole path with someone non-technical, watch without helping, and write down where they stop.

## Legal and naming

- The product name still needs its trademark checks.
- Epic's name and marks can be used only under its Trademark Usage Guidelines. Check every place the UI and docs mention
  it, and how the project may describe itself.
- `docs/intended-use.md` must hold up once strangers depend on this: it isn't a medical device, and any prediction or
  risk feature has to be reviewed against that.
- Sharing Epic's material is by link only. Keep it out of the repository and images.

## Order of work

1. Real use at home: two hospitals connected and used for a while.
2. The sandbox trial of dynamic clients. Everything about the connection plan depends on the answer.
3. Decide who holds the registration, with legal advice.
4. First-run and install simplification, which every user meets before anything else.
5. Build the connection path, then watch a non-technical person use it.
