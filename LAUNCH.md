# Launch guide (first time, PowerShell on Windows)

This gets the tracker ready to go live on free services **without deploying anything yet**. Every
step that creates something online is marked **[creates account]** or **[creates service]**, so you
know when you are leaving your own computer. Nothing in this repository deploys by itself.

The free path, in one line: **Neon** keeps the data, **Render** runs the site, **Brevo** sends the
sign-in emails, **EskomSePush** is optional. **Cloudflare** is only needed if you buy your own domain.
(`DEPLOY.md` is the older, paid-after-credit AWS route. Use this file first.)

**Safety rules**

- Secrets go only in your local `.env` and in the Render "Environment" page. Never in a file git
  tracks, a chat, a screenshot or an issue.
- Run `git status` before every `git add`. Never `git add .`.
- If a step does not match your screen, stop and tell me what the screen says.

## 0. Deploy day in one sitting

Block about three hours with nothing else on. The only slow parts are waiting for Brevo to approve a
new account and for Render to build. Do the approval-based sign-ups first so they run in the background.

**Before you sit down (10 minutes, nothing is created):**

- [ ] Docker Desktop is running, and `git`, `python` and PowerShell open from the project folder.
- [ ] You can open the email address you will use as the sender (Brevo emails it a link).
- [ ] A place for secrets that is not a chat: a password manager, or just your `.env`.
- [ ] You are on `main` and up to date: `git checkout main; git pull`.
- [ ] Browser tabs ready: neon.com, brevo.com, esp.info, render.com. (aws.amazon.com only for the AWS route.)

**Order and rough time:**

| # | What | Minutes | Creates something online? |
|---|---|---|---|
| 1 | Code ready, tests pass (section 3, step 1) and keys made (step 2) | 15 | no |
| 2 | Brevo sign-up and sender (step 4). Start now, approval can take a while | 10 | yes, account |
| 3 | ESP token and push keys (step 5), optional. Start now, ESP may need approval too | 10 | yes, account |
| 4 | Neon project, PostGIS, tables (step 3) | 15 | yes, account |
| 5 | `python -m app.verify` until no `FAIL` (step 6) | 10 | no |
| 6 | Render service and `BASE_URL` fix (steps 7 and 8) | 30 | yes, service |
| 7 | Live test: sign in, make a report, check the map (step 8) | 15 | no |
| 8 | Optional: municipality account (step 10) | 5 | no |

If Brevo has not approved you yet, the site still works for browsing. Sign-in emails need Brevo, so wait for
the approval email before the live test. Stopping after step 5 is safe: nothing is public until Render.

**Terraform and AWS are not part of this free route.** If you want to rehearse the AWS route without
creating anything, open `DEPLOY.md` and stop before its step 5 `terraform apply`. The commands
`terraform init`, `terraform validate` and `terraform plan` create nothing. `terraform apply` is the only one
that starts charges, and nobody should run it until you have set the $1 budget alert described in `DEPLOY.md`.

## 1. Accounts and services

Prices checked on 2026-12-13. **Unverified** means I could not confirm it from the company's own page.

| Service | Why | Plan and cost | Card needed? | Source |
|---|---|---|---|---|
| GitHub | holds the code, Render reads it | Free, you already have it | no | |
| Neon | the database (needs PostGIS) | Free: 1 GB per project, 100 compute hours a month, sleeps after 5 minutes idle, permanent | no | neon.com/pricing |
| Render | runs the site | Free web service: 750 hours a month, sleeps after 15 minutes without visitors and takes about a minute to wake, no disk, free https on `onrender.com` | **unverified** (their page does not say; sign in with GitHub and see) | render.com/docs/free |
| Brevo | sign-in emails | Free: up to 300 emails a day; a new account must be approved before sending | no | brevo.com/pricing |
| EskomSePush (optional) | loadshedding data | Free: 50 credits a day | **unverified** (I could not open ESP's own docs) | other people's projects |
| Cloudflare (optional) | https and DNS for your own domain | Free plan, 0 | no | cloudflare.com/plans |
| A domain name (optional) | a nicer address | Cloudflare sells at cost, "starting at $7.85" (**unverified** whether that is per year) | yes | cloudflare.com/plans |

**Avoid on purpose:** Render's free Postgres (it is deleted 30 days after creation, so Neon is
better) and AWS (it costs money once the 6-month credit ends).
**Total for the free path: 0.** The only likely cost is a domain, and you can skip it.

## 2. Settings: what each one is and where it is pasted

The full list with comments is in `.env.example`. "Render" means the service's **Environment** tab.
On the AWS route the same settings go in Parameter Store instead of Render; the names are in `DEPLOY.md`.
Nothing is pasted in GitHub Actions (CI makes its own throwaway database and needs no secrets) or in
Cloudflare (it only gets a DNS record, see step 9).

| Setting | Local `.env` | Render | GitHub Actions | Cloudflare | Where you get it |
|---|---|---|---|---|---|
| `DATABASE_URL` | yes | yes | no | no | Neon, **Connect**, pooling on (host has `-pooler`) |
| `MIGRATION_DATABASE_URL` | yes | no | no | no | Neon, **Connect**, pooling off (direct) |
| `SECRET_KEY` | yes | yes (a different one) | no | no | you make it, step 3 |
| `BASE_URL` | yes | yes | no | no | your site address, no slash at the end |
| `BREVO_API_KEY` | yes | yes | no | no | Brevo, SMTP & API, API keys |
| `MAIL_FROM` | yes | yes | no | no | the sender you verified in Brevo |
| `ESP_TOKEN` | optional | optional | no | no | ESP, free token |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | optional | optional (all three, or none) | no | no | `python -m app.push_keys`, step 5 |
| `POLLER_ENABLED` | no | leave `false` | no | no | |
| `PORT` | no | no, Render sets it | no | no | |
| `TEST_DATABASE_URL`, `BENCH_DATABASE_URL` | yes, local only | no | no | no | `docker compose up -d db` |
| `SMTP_*` | no | no | no | no | only if you refuse Brevo |

## 3. First-timer steps

1. **Get the code ready.** In PowerShell, in the project folder:
   ```powershell
   git checkout main; git pull
   Copy-Item .env.example .env
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt -r requirements-dev.txt
   ```
   Check `ruff check .` and `pytest -q` pass (start `docker compose up -d db` first). If they do, go on. If not, tell me the first red line.

2. **Make your two secret keys.** Run this twice and keep the two outputs apart:
   ```powershell
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
   Paste the first into `.env` as `SECRET_KEY=`. Keep the second for Render in step 7.

3. **Neon (database)** **[creates account]**. Go to https://neon.com and sign up. Create a project
   named `sa-tracker` in a Europe region. In **SQL Editor** run `CREATE EXTENSION IF NOT EXISTS postgis;`.
   Press **Connect**, copy the string with pooling **on** into `.env` as `DATABASE_URL=`, and the
   string with pooling **off** as `MIGRATION_DATABASE_URL=`. Check by running
   `alembic upgrade head`: the last line should mention `0009`, with no red error. If it works,
   go on. If PostGIS is "not available", stop and tell me (the free plan may not allow it).

4. **Brevo (email)** **[creates account]**. Sign up at https://www.brevo.com. Under
   **Senders, domains & dedicated IPs**, then **Senders**, add the address you want sign-in mail to
   come from, then click the link Brevo emails you. Under **SMTP & API**, **API keys**, generate a key
   and copy it at once. In `.env` set `BREVO_API_KEY=` and `MAIL_FROM=` (the verified address). Menu
   names move around, so look for "Senders" and "API keys". A new Brevo account may need approval before it sends.

5. **EskomSePush (optional)** **[creates account]**. Go to https://esp.info, find the API section and
   ask for a free token. Put it in `.env` as `ESP_TOKEN=`. Skip this step if you do not want it; the site works without it.

   **Push alerts (optional, free).** Run `python -m app.push_keys`. It prints three lines starting
   `VAPID_PUBLIC_KEY=`, `VAPID_PRIVATE_KEY=` and `VAPID_SUBJECT=`. Paste all three into `.env`, and change
   the subject to `mailto:` plus your real email. The private key is a secret. Skip this if you do not want
   alerts; the site works without them. More in `docs/PUSH_ALERTS.md`.

6. **Verify everything with one command:**
   ```powershell
   python -m app.verify
   ```
   It prints one line per setting and never prints a secret. Check every line says `OK`, `SKIP` or
   `WARN`. If a line says `FAIL`, read its message, it says what to do. Run it again until nothing
   fails. (The ESP check spends 1 of your 50 daily credits. Brevo is only asked who you are, no email is sent.)
   What each line checks:
   - `SECRET_KEY`: set and at least 32 characters.
   - `BASE_URL`: starts with http or https (`WARN` while it points at your own computer).
   - `DATABASE_URL`: connects, PostGIS is on, and the tables are at the newest migration.
   - `ESP_TOKEN`: the token works (`SKIP` if empty).
   - `BREVO_API_KEY`: the key works **and** `MAIL_FROM` is a verified sender.
   - `VAPID_*`: the two keys are a matching pair (`SKIP` if empty, `WARN` if the subject is still `example.com`).

7. **Render (the site)** **[creates service]**. This is the first step that puts the site online.
   Only do it when step 6 shows no `FAIL`. Go to https://render.com, sign up with GitHub, then
   **New**, **Web Service**, pick `thatoSM/sa-services-tracker`. Set **Language** to **Docker**,
   **Instance type** to **Free**, **Health check path** to `/health`. Under **Environment** add:
   `DATABASE_URL` (pooled Neon string), `SECRET_KEY` (the second key), `BREVO_API_KEY`, `MAIL_FROM`,
   `BASE_URL` (put `https://sa-tracker.onrender.com` for now), and `ESP_TOKEN` if you have one. For alerts also add `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and
   `VAPID_SUBJECT` (the same three values as `.env`).
   Press **Create Web Service** and wait for "Live". Do **not** run migrations from Render: you
   already ran `alembic upgrade head` against Neon in step 3.

8. **Fix `BASE_URL`.** Render shows your real address at the top of the service page. If it differs
   from what you typed, edit `BASE_URL` on the Environment tab and let it redeploy. Then check the
   site: `Invoke-RestMethod https://<your-address>/health` should print `status ok`. If it does,
   open the address in a browser and sign in with your own email. If the email does not arrive,
   look in spam, then run `python -m app.verify` again.

9. **Your own domain (optional, may cost money).** Buy a domain (Cloudflare Registrar is at cost),
   add it to Cloudflare, then in Render open **Settings**, **Custom Domains**, add it, and create
   the DNS record Render shows you in Cloudflare (Render tells you the exact name and target).
   Set `BASE_URL` to the new `https://` address on Render and locally. Cloudflare holds no secrets.

10. **Make a municipality account (optional).** After signing in once on the live site, run this
    on your computer (your `.env` must point at the Neon database):
    ```powershell
    python -m app.admin set-role you@example.com municipality
    ```

## 4. Things to know before real users

- Render's free site sleeps after 15 minutes. The first visitor waits about a minute. The status-page poller cannot run while it sleeps, so leave `POLLER_ENABLED=false`.
- Neon's free database also sleeps after 5 minutes; the first request after a quiet spell is slow.
- Free Render has no disk. Nothing is stored there, all data lives in Neon.
- Nothing here has been run against the real services yet. The checks in step 6 are the first real test.

## 5. If something fails

| What you see | Most likely cause | What to do |
|---|---|---|
| `python -m app.verify` says `DATABASE_URL` cannot connect | a space or quote copied with the string, or Neon was asleep | copy the string again, run verify a second time (the first call wakes Neon) |
| `alembic upgrade head` says `postgis` or `geometry` is missing | step 3 SQL was not run in this Neon project | run `CREATE EXTENSION IF NOT EXISTS postgis;` in the Neon SQL Editor, then migrate again |
| Verify says Brevo sender not verified | you have not clicked Brevo's email link | open the Brevo email, click the link, run verify again |
| Brevo says 401 | key copied wrongly | generate a new key, paste it again |
| Sign-in email never arrives | spam folder, or Brevo account not approved yet | check spam, then Brevo's inbox for a message from their team |
| Sign-in link in the email opens `localhost` | `BASE_URL` on Render is wrong | edit `BASE_URL` on Render, wait for the redeploy, ask for a new link |
| Render build fails | a missing `Dockerfile` setting | in the service, Language must be **Docker**; send me the last red lines of the build log |
| Render says live but the page takes a minute | free service was asleep | wait, then reload. This is normal |
| `/health` fails | the app crashed at start | Render, **Logs** tab, send me the last 30 lines |

## 6. Teardown

1. Render: open the service, **Settings**, scroll to **Delete Web Service**.
2. Neon: open the project, **Settings**, **Delete project**.
3. Brevo: delete the API key (**SMTP & API**, **API keys**), and the sender if you like. ESP: stop using the token (ask them to revoke it if you can).
4. Cloudflare and domain: remove the DNS record. A bought domain renews on its own unless you switch off auto-renew.
5. Local: delete `.env` if you no longer need it, and rotate any key you ever pasted somewhere you should not have.
6. Check: Render and Neon dashboards list nothing, and no bill arrives. Nothing was created in AWS by this guide.
