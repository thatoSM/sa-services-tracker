# Deploy guide (first time, PowerShell on Windows)

This takes you from nothing to a running website. It uses four outside services. Read the
**Costs** section first. Nothing here has ever been run end to end by the people who wrote it, so
if a step does not match what you see, stop and tell me what the screen says.

**Rules that keep you safe**

- Secrets (the Neon address, the ESP token, the Brevo key, your AWS key) go only in your local
  `.env` file and in AWS Parameter Store. Never paste them into a file that git tracks, an issue,
  or a chat.
- Run `git status` before every `git add`, and never use `git add .`.
- Do the steps in order. Each ends with a check: "if it works do X, if not do Y".

**Which guide?** `LAUNCH.md` is the free route (Neon, Render, Brevo) and has the one-sitting
deploy-day plan. This file is the AWS and Terraform route. It is the only route that uses
Terraform, and it costs money once the AWS credit ends. Nothing in this repo ever runs
`terraform apply` for you.

## Costs (checked 2026-12-13)

| Service | What you use | Cost | Where I got it |
|---|---|---|---|
| Neon | Free plan: 1 GB storage per project, 100 compute hours a month, sleeps after 5 minutes idle, no card needed | 0 | neon.com/pricing |
| EskomSePush API | Free plan: 50 credits a day | 0 | other people's projects that use it; I could not open ESP's own docs, so **unverified** |
| Brevo | Free plan: up to 300 emails a day, no card needed, account must be approved before sending | 0 | brevo.com/pricing |
| AWS | New accounts get a Free Plan: 100 US dollars of credit, up to 100 more for trying services, lasts 6 months or until the credit is used, then the account closes unless you upgrade | 0 while credit lasts | aws.amazon.com/free |
| AWS server | `t3.small` and `t3.micro` are listed as free-plan eligible. Without credit, a `t3.small` is roughly 15 US dollars a month | 0 on credit | eligibility: AWS EC2 docs; the monthly price is **unverified**, check the AWS pricing calculator |
| AWS fixed IP | A public IPv4 address is charged by the hour, roughly 4 US dollars a month | uses credit | **unverified**, from memory |

When the Free Plan ends, or if you upgrade, expect roughly 15 to 25 US dollars a month. Create the
$1 budget alert in step 4 before you apply anything, and tear everything down (last section) when you are done.

## What goes where (AWS route)

Your local `.env` is for running things on your own computer. The AWS server cannot see it. It
reads Parameter Store when it starts (step 6). The names match `.env.example`.

| Setting | `.env` name | Parameter Store name | Type | Required? |
|---|---|---|---|---|
| Neon pooled string | `DATABASE_URL` | `/sa-tracker/database_url` | SecureString | yes (else the server runs its own slower database) |
| Neon direct string | `MIGRATION_DATABASE_URL` | `/sa-tracker/migration_database_url` | SecureString | yes if you use the pooled string |
| Site address | `BASE_URL` | `/sa-tracker/base_url` | String | yes, set after apply |
| Brevo key | `BREVO_API_KEY` | `/sa-tracker/brevo_api_key` | SecureString | yes for real sign-in |
| Verified sender | `MAIL_FROM` | `/sa-tracker/mail_from` | String | yes with Brevo |
| ESP token | `ESP_TOKEN` | `/sa-tracker/esp_token` | SecureString | optional |
| Poller on | `POLLER_ENABLED` | `/sa-tracker/poller_enabled` | String (`true`) | optional |
| Poller minutes | `POLL_MINUTES` | `/sa-tracker/poll_minutes` | String | optional |
| Push public key | `VAPID_PUBLIC_KEY` | `/sa-tracker/vapid_public_key` | String | optional (push alerts), set with the private key |
| Push private key | `VAPID_PRIVATE_KEY` | `/sa-tracker/vapid_private_key` | SecureString | optional, secret |
| Push contact | `VAPID_SUBJECT` | `/sa-tracker/vapid_subject` | String (`mailto:you@gmail.com`) | optional, use your real email |
| Cookie signing key | `SECRET_KEY` | `/sa-tracker/secret_key` | SecureString | Terraform makes it, you paste nothing |

The server rewrites its settings every time it starts, so after you change a parameter run
`sudo systemctl restart sa-tracker` (step 7 shows how to open the shell).

These Terraform settings in `infra\terraform\terraform.tfvars` are not secret:
`aws_region` (use `eu-west-1`), `instance_type` (use `t3.micro`) and `alert_email` plus
`monthly_budget_usd` (your email and `1`).

## Step 1. Neon (the database)

1. Go to https://neon.com and sign up (the email or Google button).
2. Create a project. Name it `sa-tracker`. Pick the region closest to your AWS region
   (`eu-west-1` is Ireland; choose a Europe region). Postgres version 16 or newer is fine.
3. Open **SQL Editor**, paste this, press **Run**:
   ```sql
   CREATE EXTENSION IF NOT EXISTS postgis;
   ```
   Check it says success. If it works, go on. If it says the extension is not available, your plan
   or region may not allow PostGIS: stop and tell me, because the site needs it.
4. Press **Connect** on the project page. You need two strings:
   - With **Connection pooling** switched **on**: this is the *pooled* string. The host contains `-pooler`.
   - With it switched **off**: this is the *direct* string.
5. Open your `.env` (copy `.env.example` to `.env` first: `Copy-Item .env.example .env`). Fill in
   ```
   DATABASE_URL=<the pooled string>
   MIGRATION_DATABASE_URL=<the direct string>
   ```
   The `postgresql://` start is fine. The app adds the driver name itself.
6. Create the tables. In the project folder:
   ```powershell
   .\venv\Scripts\Activate.ps1
   alembic upgrade head
   ```
   Check the last line mentions `0009` or later with no red error. If it works, go on. If you see a
   connection or SSL error, re-copy the string with no spaces; if it says `postgis` is missing, redo step 3.
7. Optional demo data (skip this for a real site): `python -m app.seed`.

## Step 2. EskomSePush token

1. Go to https://esp.info, find the API section and ask for a free API token. The page may have
   moved; look for "API" or "developer". (I could not open ESP's own docs from here.)
2. Put it in `.env` as `ESP_TOKEN=...`.
3. Run `python -m app.sources.esp`. Check it prints `Eskom stage:` and a quota with numbers. If it
   works, go on. If you see 401, the token is wrong. If you see 404, tell me the message, because
   then a path in my code is wrong. Each run costs 1 of your 50 daily credits.

## Step 3. Brevo (sign-in email)

1. Go to https://www.brevo.com and sign up. Brevo may take some time to approve a new account
   before it lets you send; if sending fails with a 4xx later, check your Brevo inbox for a
   message from their team.
2. Verify a sender: in Brevo open **Senders, domains & dedicated IPs**, then **Senders**, then add
   the email address you want sign-in emails to come from (for example your Gmail) and click the
   link Brevo emails to you. Menu names change, so look for "Senders".
3. Make an API key: top right menu, **SMTP & API**, **API keys**, **Generate a new API key**. Copy
   it now, you cannot see it again.
4. In `.env` set:
   ```
   BREVO_API_KEY=<the key>
   MAIL_FROM=<the verified sender address>
   ```
5. Test it: run `uvicorn app.main:app --reload`, open http://localhost:8000/signin and ask for a
   link for your own address. Check the email arrives (look in spam). If it works, go on. If
   nothing arrives, read the console for a line starting `Brevo did not send` and tell me the
   number in brackets (401 means a wrong key, 400 usually means the sender is not verified).

## Step 4. AWS account and tools

1. Sign up at https://aws.amazon.com/free and choose the **Free** plan. Sign in to the console.
2. Make a user for Terraform (do not use your main login for this): console, **IAM**, **Users**,
   **Create user**, name `terraform-sa-tracker`, then **Attach policies directly**, tick
   **AdministratorAccess**, create it. This is broad, so we delete it at the end.
3. Open the user, **Security credentials**, **Create access key**, choose **Command Line Interface**,
   and copy the key id and secret somewhere private for the next step.
4. Install the tools (PowerShell, then close and reopen it):
   ```powershell
   winget install Amazon.AWSCLI
   winget install Hashicorp.Terraform
   ```
   You also need Docker Desktop running (you already use it for the tests).
5. Run `aws configure` and enter the key id, the secret, the region `eu-west-1`, and output `json`.
   Check: `aws sts get-caller-identity` prints your account number. If it works, go on. If it
   fails, run `aws configure` again.
6. Billing safety, do this before step 5. In the console search for **Billing and Cost Management**,
   open **Budgets**, **Create budget**, **Use a template (simplified)**, **Monthly cost budget**, name it
   `sa-tracker-1-dollar`, amount `1.00`, add your email, **Create budget**. Check it shows in the list.
   If it does, go on. If not, do not apply anything. A budget only sends an email. It does not stop
   spending, and AWS reports costs with a delay, so also check **Billing**, **Bills** the day after.
   The Free Plan (not a budget) is what stops you paying, so choose **Free** when you sign up.
   The Terraform below also creates a forecast-based alert if you give it your email.

## Step 5. Build the AWS pieces (plan, then apply)

```powershell
cd infra\terraform
Copy-Item terraform.tfvars.example terraform.tfvars
notepad terraform.tfvars
```
In the file, set `instance_type = "t3.micro"` (the database is now on Neon, so the small server is
enough), `alert_email = "you@example.com"` and `monthly_budget_usd = 1`. Save and close.

1. `terraform init`. Check it ends with "successfully initialized". If not, read the red text
   (usually no internet or a typo in the file).
2. `terraform plan`. Check it lists things to add (about 15 with `alert_email` set, 14 without) and **no** changes or destroys. If it
   shows anything to destroy, stop.
3. `terraform apply`. Read the list, type `yes`. This is the step that starts costing credit.
   Check it prints `website_url`, `ecr_repository_url` and `instance_id`. If it fails, copy the last
   red lines to me. It is safe to run `terraform apply` again after a fix.

## Step 6. Give the server your secrets (Parameter Store)

The server reads these when it starts. Use **single quotes** so PowerShell does not change them.
Replace the parts in angle brackets.

```powershell
$r = "eu-west-1"
aws ssm put-parameter --region $r --name /sa-tracker/database_url --type SecureString --overwrite --value '<pooled Neon string>'
aws ssm put-parameter --region $r --name /sa-tracker/migration_database_url --type SecureString --overwrite --value '<direct Neon string>'
aws ssm put-parameter --region $r --name /sa-tracker/esp_token --type SecureString --overwrite --value '<ESP token>'
aws ssm put-parameter --region $r --name /sa-tracker/brevo_api_key --type SecureString --overwrite --value '<Brevo key>'
aws ssm put-parameter --region $r --name /sa-tracker/mail_from --type String --overwrite --value '<verified sender address>'
```
Check each prints a `Version` number. If one fails with access denied, `aws configure` may have the wrong key.

Optional push alerts: run `python -m app.push_keys` on your computer and copy its three lines into
the three `vapid_` parameters in the table above (same `aws ssm put-parameter` form, one per line,
`SecureString` for the private key). Set both keys or neither. Then restart the service (step 7).

Also set the website address once you know it (it is in `website_url`; it starts with `http://`):
```powershell
aws ssm put-parameter --region $r --name /sa-tracker/base_url --type String --overwrite --value 'http://<the website_url address>'
```
Sign-in links use this address, so it must be right.

## Step 7. Push the Docker image and start the site

From the project folder (not `infra\terraform`):
```powershell
$repo = terraform -chdir=infra/terraform output -raw ecr_repository_url
aws ecr get-login-password --region eu-west-1 | docker login --username AWS --password-stdin $repo.Split("/")[0]
docker build -t sa-services-tracker .
docker tag sa-services-tracker:latest "${repo}:latest"
docker push "${repo}:latest"
```
Check `docker push` ends with a digest line. If login fails, redo `aws configure`.

Now start it: in the AWS console open **EC2**, **Instances**, pick `sa-tracker`, **Connect**,
**Session Manager**, **Connect**, and run
```
sudo systemctl restart sa-tracker
```
Wait a minute and open `website_url` in a browser. Check you see the map page. If it works, you are
live (over plain http, see limits below). If not, in the same shell run
`sudo docker ps` and `sudo journalctl -u sa-tracker -n 50` and send me the last lines.

Then sign in with your own email to test the whole chain (Brevo, the link, the cookie).

## Limits you should know

- Plain http only. Anyone on the same network as a visitor could read their sign-in link. Add https
  (a domain plus a load balancer or a proxy) before real users.
- Neon's free database sleeps after 5 minutes idle, so the first request after a quiet period is slow.
- The status-page poller is off unless you add the Parameter Store value `/sa-tracker/poller_enabled` set to `true` (see the table above), then restart the service. The AWS server stays on, so the poller works there.
- Nothing is backed up by me. Neon has its own restore features; read what the free plan includes.

## Tear down (do this when you are finished, or to stop all costs)

1. Remove what Terraform made: `cd infra\terraform`, then `terraform destroy`, type `yes`.
   Check it ends with "Destroy complete". It also deletes stored images.
2. Delete the secrets you added by hand (Terraform does not know about them):
   ```powershell
   aws ssm delete-parameters --region eu-west-1 --names /sa-tracker/database_url /sa-tracker/migration_database_url /sa-tracker/esp_token /sa-tracker/brevo_api_key /sa-tracker/mail_from /sa-tracker/base_url /sa-tracker/poller_enabled /sa-tracker/poll_minutes /sa-tracker/vapid_public_key /sa-tracker/vapid_private_key /sa-tracker/vapid_subject
   ```
3. Delete the IAM user `terraform-sa-tracker` (IAM, Users, delete) so its key stops working.
4. Neon: project **Settings**, **Delete project**. Brevo: delete the API key. ESP: revoke the token
   if they let you.
5. Check the AWS **Billing** page the next day shows no running EC2 instance or fixed IP.
   If you want AWS to stop entirely, close the AWS account from **Account** settings.
