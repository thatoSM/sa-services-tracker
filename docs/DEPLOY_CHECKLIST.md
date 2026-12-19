# Final deploy checklist (first time, PowerShell on Windows)

Do the steps in this order. Each step ends with "check X, if it works do Y, if not do Z". Money
risk is marked with `[COST]`. Free-tier limits were checked on 2026-12-14 unless marked unverified.
Details for each step are in `LAUNCH.md` (free Render route) and `DEPLOY.md` (AWS route).

Safety rules for every step:

- Secrets go only in your local `.env` file and in AWS Parameter Store. Never in a file git tracks, a chat or a screenshot.
- Run `git status` before every `git add`. Never use `git add .`.
- If a screen does not match this list, stop and send me what it says.

## Step 0. Get the code and a clean `.env`

```powershell
git checkout main; git pull
Copy-Item .env.example .env
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt -r requirements-dev.txt
python -c "import secrets; print(secrets.token_hex(32))"
```

Paste the printed text into `.env` as `SECRET_KEY=`. Check `.env` is not listed by `git status`. If it
works, go on. If `.env` shows up in `git status`, stop and tell me.

## Step 1. EskomSePush token and one real check

Cost: free plan, 50 credits a day, no card known. `[COST]` only if you pick a paid plan, so do not.
Unverified: I could not open ESP's own docs, and the code's paths came from their 3.1 OpenAPI file
and were never tried against the live service.

1. Open https://esp.info, find the API or developer section and request a free token.
2. In `.env` set `ESP_TOKEN=<the token>`.
3. Run `python -m app.verify`. The ESP line spends 1 of your 50 daily credits.
4. Check the ESP line says `OK`. If it works, go on. If it says 401, the token is wrong, copy it again.
   If it says 404 or anything about a path, the code is wrong, send me the exact line. If you cannot
   get a token, leave `ESP_TOKEN` empty, the site works without it and the line says `SKIP`.

## Step 2. Brevo (sign-in email)

Cost: free plan, up to 300 emails a day, no card. A new account may need approval before sending.

1. Sign up at https://www.brevo.com.
2. Open **Senders, domains & dedicated IPs**, then **Senders**, add the address you want mail to come
   from (your Gmail is fine) and click the link Brevo emails you.
3. Top right menu, **SMTP & API**, **API keys**, **Generate a new API key**. Copy it at once, it is shown once.
4. In `.env` set `BREVO_API_KEY=<key>` and `MAIL_FROM=<the verified address>`.
5. Run `python -m app.verify`. Check the Brevo line says `OK`. If it works, go on. If it says the
   sender is not verified, redo item 2. If it says 401, generate the key again.

## Step 3. Neon database with PostGIS

Cost: free plan, 1 GB storage per project, 100 compute hours a month, sleeps after 5 minutes idle, no card.

1. Sign up at https://neon.com. Create a project named `sa-tracker` in a Europe region.
2. Open **SQL Editor**, paste `CREATE EXTENSION IF NOT EXISTS postgis;` and press **Run**.
   Check it reports success. If it works, go on. If it says the extension is unavailable, stop and tell me.
3. Press **Connect**. Copy the string with **Connection pooling** on (host contains `-pooler`) into
   `.env` as `DATABASE_URL=`. Switch pooling off, copy that string into `.env` as `MIGRATION_DATABASE_URL=`.
4. Create the tables: `alembic upgrade head`. Check the last line mentions `0009` or later with no red error.
   If it works, go on. If you see a connection or SSL error, copy the strings again with no spaces.
5. Run `python -m app.verify`. Check no line says `FAIL`. If one does, read its message and fix that line first.

## Step 4. Municipality phone numbers (official sources only)

Cost: none. This step is allowed to end with nothing added. The list `MUNICIPALITY_CONTACTS` in
`app/howto.py` is empty on purpose, and the site tells people "No checked number for this
municipality yet." That is better than a wrong number.

If you want to add one:

1. Go to the municipality's own website, not a directory or a social media post. Examples:
   https://www.capetown.gov.za, https://www.joburg.org.za, https://www.tshwane.gov.za,
   https://www.durban.gov.za, https://www.ekurhuleni.gov.za. Find the page for faults or emergencies.
2. Check the number against a recent bill from that municipality, then phone it once and confirm it is
   the right department.
3. Add one line in `app/howto.py`. The name must match the area's `municipality` text exactly:
   ```python
   MUNICIPALITY_CONTACTS = {
       ("City of Cape Town", "electricity"): "<number you verified>",
   }
   ```
4. Run `ruff check .` and `pytest -q`. If it works, make a pull request with the source page address in the description.
   If not, undo the line.

Do not copy a number from me or from a search result without doing items 1 and 2. The Eskom number in
the code (08600 37566) is also unchecked, so check it on https://www.eskom.co.za too.

## Step 5. AWS account and the $1 budget alert, before any `terraform apply`

`[COST]` This is the step that protects your money. A budget alert only sends an email. It does not
stop or shut down anything, and AWS reports spending with a delay of hours, so an alert can arrive
after the money is spent. The real protection is the Free Plan (below) and tearing down when finished.

Free limits (source: AWS Free Tier blog and aws.amazon.com/free): a new account chooses a Free Plan or a
Paid Plan. Both get 100 US dollars of credit, and you can earn up to 100 more with set-up tasks.
The Free Plan lasts 6 months or until the credit is gone, whichever is first, and AWS says it makes
sure you pay nothing until you upgrade to the Paid Plan. Pick **Free**, never **Paid**. Not checked:
which server sizes the Free Plan allows, and the price of a public IP address, so check the AWS pricing
page before you apply.

1. Go to https://aws.amazon.com/free, choose **Create a Free Account** and pick the **Free** plan.
   AWS may ask for a card at sign-up (unverified). Sign in to the console as the root user.
2. Add multi-factor sign-in to the root user: top right account name, **Security credentials**,
   **Assign MFA device**. Check it asks for a code at the next sign-in.
3. Create the $1 budget. Search **Billing and Cost Management** in the console search bar, left menu
   **Budgets**, **Create budget**, choose **Use a template (simplified)**, then **Monthly cost budget**.
   Name it `sa-tracker-1-dollar`, set the amount to `1.00`, enter your email, press **Create budget**.
   (Alternatively choose **Zero spend budget**, which emails you when spending passes 0.01.)
4. Check the budget appears in the Budgets list. If it does, go on. If it does not, redo item 3, do not apply anything yet.
5. Make a Terraform user, not your root login: **IAM**, **Users**, **Create user**, name
   `terraform-sa-tracker`, **Attach policies directly**, tick **AdministratorAccess**, create it. Open
   the user, **Security credentials**, **Create access key**, choose **Command Line Interface**, copy
   the id and secret somewhere private.
6. Install the tools, then close and reopen PowerShell:
   ```powershell
   winget install Amazon.AWSCLI
   winget install Hashicorp.Terraform
   aws configure
   aws sts get-caller-identity
   ```
   Enter the key id, the secret, region `eu-west-1`, output `json`. Check the last command prints your
   account number. If it fails, run `aws configure` again.

## Step 6. Terraform: init, plan, apply

`[COST]` `terraform apply` is the moment charges can start. The code creates one server, a 20 GB disk, a
fixed public IP and an image store. All of it should sit inside the Free Plan credit, but the fixed IP
and the server are charged by the hour without it, roughly 15 to 25 US dollars a month in total
(unverified, check the AWS pricing calculator).

```powershell
cd infra\terraform
Copy-Item terraform.tfvars.example terraform.tfvars
notepad terraform.tfvars
```

In the file set `instance_type = "t3.micro"`, `alert_email = "<your email>"` and `monthly_budget_usd = 1`,
then save. Terraform then makes a second, forecast-based alert on top of your console budget.

1. `terraform init`. Check it says "successfully initialized". If not, read the red text, usually no internet or a typo.
2. `terraform plan`. Check it lists about 15 things to add and none to change or destroy. If it shows
   anything to destroy, stop.
3. Before applying, put your secrets in Parameter Store (the server reads them at start). Use single quotes:
   ```powershell
   $r = "eu-west-1"
   aws ssm put-parameter --region $r --name /sa-tracker/database_url --type SecureString --overwrite --value '<pooled Neon string>'
   aws ssm put-parameter --region $r --name /sa-tracker/migration_database_url --type SecureString --overwrite --value '<direct Neon string>'
   aws ssm put-parameter --region $r --name /sa-tracker/esp_token --type SecureString --overwrite --value '<ESP token>'
   aws ssm put-parameter --region $r --name /sa-tracker/brevo_api_key --type SecureString --overwrite --value '<Brevo key>'
   aws ssm put-parameter --region $r --name /sa-tracker/mail_from --type String --overwrite --value '<verified sender>'
   ```
   Check each prints a `Version` number. Skip the ESP line if you have no token.
4. `terraform apply`, read the list, type `yes`. Check it prints `website_url`, `ecr_repository_url`
   and `instance_id`. If it fails, send me the last red lines. Running apply again after a fix is safe.
5. Set the website address the sign-in links use, with the `website_url` value:
   `aws ssm put-parameter --region $r --name /sa-tracker/base_url --type String --overwrite --value 'http://<website_url address>'`
6. Push the image and start the site, from the project folder (not `infra\terraform`):
   ```powershell
   $repo = terraform -chdir=infra/terraform output -raw ecr_repository_url
   aws ecr get-login-password --region eu-west-1 | docker login --username AWS --password-stdin $repo.Split("/")[0]
   docker build -t sa-services-tracker .
   docker tag sa-services-tracker:latest "${repo}:latest"
   docker push "${repo}:latest"
   ```
   Then in the console open **EC2**, **Instances**, `sa-tracker`, **Connect**, **Session Manager**, **Connect**,
   and run `sudo systemctl restart sa-tracker`. Wait a minute and open `website_url`.
   Check you see the map page. If it works, sign in with your own email to test the whole chain.
   If not, run `sudo docker ps` and `sudo journalctl -u sa-tracker -n 50` and send me the last lines.

## Step 7. The day after

1. Open **Billing and Cost Management**, **Bills**. Check the charges say 0 or are covered by credit.
   If real charges show, run `terraform destroy` now and tell me.
2. Know the limits: plain http only, no backups, Neon sleeps after 5 minutes idle.

## Tear down (stops all costs)

1. `cd infra\terraform` then `terraform destroy`, type `yes`. Check it ends with "Destroy complete".
2. Delete the secrets you added by hand:
   `aws ssm delete-parameters --region eu-west-1 --names /sa-tracker/database_url /sa-tracker/migration_database_url /sa-tracker/esp_token /sa-tracker/brevo_api_key /sa-tracker/mail_from /sa-tracker/base_url /sa-tracker/poller_enabled /sa-tracker/poll_minutes /sa-tracker/vapid_public_key /sa-tracker/vapid_private_key /sa-tracker/vapid_subject`
3. Delete the IAM user `terraform-sa-tracker`, so its key stops working.
4. Delete the Neon project and the Brevo API key.
5. Check **Billing** the next day shows no running server or fixed IP.

## Free route instead of AWS

If you do not want AWS at all, `LAUNCH.md` runs the same site on Render's free plan with Neon and Brevo. Steps
1 to 4 above are the same. You then skip Steps 5 and 6.
