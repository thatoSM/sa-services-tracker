# Offline use (PWA)

The site is an installable web app that keeps working when the signal drops. It costs nothing
to run: there is no push service, no extra server and no paid map. Everything is files in
`app/static/` plus one database column.

## What works with no signal

| Thing | What the person sees |
|---|---|
| Home page, `/lite`, `/areas`, `/report` and any page they opened | The last saved copy, with a yellow "Offline, as of <time>" banner at the top. |
| The map | The last saved list of incidents, the same banner, and any map pictures they already looked at. |
| A page never opened | A small "You are offline" page with links. |
| Reporting a problem | The report is saved on the phone and sent when the signal returns. |

The banner is the honest part. An old copy is never shown without saying how old it is.
Pages say "confirmed by N people", never "official", online or offline.

## How it works

- `/manifest.webmanifest` and the icons in `app/static/icons/` make the site installable.
  (`scripts/make_icons.py` draws the icons with the standard library.)
- `/sw.js` is the service worker. It is served from the root so it covers every page.
  - Pages and `/api/incidents` go to the network first. The last good answer is saved with
    the time it was saved. If the network fails, the saved copy is returned, and for pages the
    banner is added. `/lite` has no scripts of its own, so the worker adds the banner.
  - Files under `/static/` (including the vendored Leaflet) are saved when the worker installs.
  - Map pictures from tile.openstreetmap.org are saved only as the person looks at them, at most
    150. Nothing is downloaded in bulk, which OpenStreetMap's tile rules do not allow.
  - It never touches a POST.
- `app/static/offline.js` runs on every page. It registers the worker, saves the main pages once
  every 3 hours (not when the phone's data saver is on), and runs the report queue.
- The `/lite` page itself still has no scripts. The worker starts working after the person has
  opened any other page once while online.

## Queued reports and the anti-fake rules

When the person sends a report, the phone first saves it in `localStorage` with a random
`client_id`, then tries to send it to `POST /api/reports`.

- **Sent once only.** `reports` has a unique `(user_id, client_id)` pair (migration 0008). A
  repeat send of the same `client_id` returns the first report with `"duplicate": true` and
  saves nothing, even if two copies arrive at the same moment. A resend does not use up the
  rate limit.
- **Limits still hold.** A new `client_id` goes through every limit: 5 reports per account per
  hour, 20 per day, 10 per IP address per hour, and 30 minutes between reports for the same
  service. A queue cannot be used to get round them.
- **Time is the server's time.** The server stamps the report when it arrives. The phone's
  clock is never trusted.
- **Stale reports are dropped.** The phone drops a saved report older than 6 hours instead of
  sending old news. It keeps at most 10.
- **Sign-in is still needed.** If the sign-in has run out, the report stays saved and the phone
  says "Sign in to send your saved reports". The email link is the only way to sign in.
- **Rejected reports are not retried.** A 4xx answer (for example, a location outside South
  Africa) removes the report and tells the person why. A 429 keeps it and waits for the
  Retry-After time. A network error or 5xx keeps it.
- **Counting is unchanged.** Reports never raise "confirmed by N people". That number counts
  distinct verified accounts that moved an incident's stage, and a resend does not change it.
- **Sign-out wipes the phone.** Signing out deletes the saved reports and the saved pages,
  which show the account's email address.

## Not done

- No Background Sync. A queued report is sent when any page of the site is open and the phone
  is online, not while the browser is closed. The browser's Background Sync is not available on
  every phone, so I left it out.
- A saved page that was signed-in shows the email address in its header until the person signs
  out or the page is refreshed online.
- The suburb shown on the lite page comes from the incident, so incidents without a suburb show
  no suburb.
