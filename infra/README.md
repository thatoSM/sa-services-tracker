# Deploying to AWS with Terraform

> The step-by-step guide for a first-timer, including Neon, the ESP token and the email key, is
> [`DEPLOY.md`](../DEPLOY.md) in the project root, and the short ordered version is
> [`docs/DEPLOY_CHECKLIST.md`](../docs/DEPLOY_CHECKLIST.md). Use those.

**Status: written but never applied.** Nothing here has created a real server yet. Read it all
before you run a command, because `terraform apply` creates things that cost money.

## What it builds

One server (EC2) that runs the website and a PostGIS database in Docker, a place to store the
Docker image (ECR), an encrypted database password in Parameter Store, a firewall that only opens
port 80, and an optional monthly cost alert. There is no SSH. You open a shell through Session
Manager in the AWS console.

Honest limits: the site uses plain http (no https), and the database lives on the server's disk
with no automatic backup. That is fine for a learning project and not for real users.

## Rough cost

A `t3.small` server, a 20 GB disk and a fixed IP are in the region of 15 to 20 US dollars a month
(set `instance_type = "t3.micro"` if the database is on Neon).
Check the current prices on the AWS pricing pages before you rely on this. Create a $1 budget in the AWS console first (see the checklist), and set `alert_email`
and `monthly_budget_usd`. A budget only emails you. It does not stop spending. `terraform destroy` removes everything.

## Secrets

- No keys or passwords are in these files. `tests/test_repo_hygiene.py` checks for common shapes.
- Terraform reads your AWS login from your own machine (`aws configure`).
- The database password is generated and stored in Terraform's state file. The state file is
  ignored by git. Never commit it and never share it.
- The ESP token is added by you, by hand (step 5 below).

## Steps (PowerShell, first time)

1. Install the AWS CLI and Terraform, then run `aws configure` and enter your own access key.
   Check: `aws sts get-caller-identity` prints your account. If it fails, redo `aws configure`.
2. Go to the folder: `cd infra/terraform`. Copy `terraform.tfvars.example` to `terraform.tfvars`
   and put your email in `alert_email`. Check: `terraform init` ends with "successfully
   initialized". If it does not, read the red text and fix the folder or your internet first.
3. Look before you build: `terraform plan`. Check that it lists about 14 things (15 with `alert_email`) to add and
   nothing to change or destroy. If anything looks wrong, stop and do not apply.
4. Build: `terraform apply`, read the list, type `yes` only if you are happy.
   Check that it prints `website_url`, `ecr_repository_url` and `instance_id`.
5. Add your ESP token (replace the text in quotes):
   `aws ssm put-parameter --region eu-west-1 --name /sa-tracker/esp_token --type SecureString --overwrite --value "YOUR_TOKEN"`
6. Push the Docker image. From the project folder:
   ```powershell
   $repo = terraform -chdir=infra/terraform output -raw ecr_repository_url
   aws ecr get-login-password --region eu-west-1 | docker login --username AWS --password-stdin $repo.Split("/")[0]
   docker build -t sa-services-tracker .
   docker tag sa-services-tracker:latest "${repo}:latest"
   docker push "${repo}:latest"
   ```
7. Start the site. In the AWS console open EC2, pick the server, Connect, Session Manager, then run
   `sudo systemctl restart sa-tracker`. Wait a minute, then open `website_url`.
   If the page does not load, run `sudo docker ps` and `sudo journalctl -u sa-tracker` in the
   same shell and read the last lines.
8. When you are done: `terraform destroy`, and type `yes`.
