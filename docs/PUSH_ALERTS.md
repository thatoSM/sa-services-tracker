# Push alerts (free, optional)

A person opens a suburb page, presses **Alert me about this suburb**, and their browser asks
permission. After that, every time an incident in that suburb moves to a new stage (logged, fault
finding, technicians fixing, restored) their device shows a notification such as:

> Power out in Sandton
> Now: logged (confirmed by 2 people). Reports from the public.

It costs nothing. The browser's own push service (Google, Mozilla, Apple or Microsoft) carries the
message. There is no account, no email and no third party to pay. It stays off until you set keys.

## How it is built

- `app/push.py` stores subscriptions, builds the message and sends it. `advance_stage()` calls it
  after a stage change is saved, so alerts only follow real, accepted changes. If sending fails the
  stage change is not affected, and sending happens on a background thread.
- A browser follows one suburb per row (`push_subscriptions`). It can follow at most 10 suburbs.
  One IP address (hashed) can create at most 20 new follows an hour.
- The server only posts to known browser push services (see `ALLOWED_PUSH_HOSTS` in `app/push.py`),
  so nobody can make the site send requests to other addresses.
- A subscription the push service says is gone (404 or 410) is deleted automatically.
- Alerts that arrive while a phone is offline are kept for 6 hours. A newer alert about the same
  incident replaces the older one.
- Alerts are sent for stage changes made through `advance_stage()`. A brand new incident (stage
  "reported") does not send one, because anyone can file a report and that would be noisy.

## Turn it on (local)

1. In PowerShell, in the project folder: `python -m app.push_keys`
2. It prints three lines. Open `.env` and paste them in (replace the empty lines). Change the
   `mailto:` address to your own email.
3. Check: `python -m app.verify` should show `OK    VAPID_*   keys match, push alerts are on`.
4. Run the site (`uvicorn app.main:app --reload`) and open a suburb page, for example
   http://localhost:8000/areas/1. Browsers allow push on `localhost` without https.

## Turn it on (Render, on launch day)

Add the same three variables on Render's **Environment** page. Push needs https, which Render gives
you. Do not put the private key anywhere except `.env` and Render's Environment page.

## Safety notes

- The private key signs your alerts. If it leaks, make a new pair. Everyone then has to press the
  button again, which is the only cost.
- The alert text always says how many people confirmed and that the reports come from the public.
  It never says official.

## How it fits with the offline (PWA) worker

A page can have only one service worker, and that is `app/static/sw.js`. It loads the alert
handlers from `app/static/push-sw.js` with `importScripts`, so `push-sw.js` holds no caching code.
`app/static/push.js` (the button) reuses the worker that `offline.js` registers, or registers
`/sw.js` itself if it gets there first. If you change `push-sw.js`, change `VERSION` in `sw.js` too
so phones fetch the new copy.
