#!/bin/bash
# Runs once when the server first starts. It installs Docker and sets up a service
# that starts the database and the website every time the server boots.
set -euo pipefail

dnf install -y docker
systemctl enable --now docker

mkdir -p /opt/sa-tracker /var/lib/sa-tracker-pg

cat > /opt/sa-tracker/start.sh <<'SCRIPT'
#!/bin/bash
set -euo pipefail
REGION="${region}"
REGISTRY="${registry}"
IMAGE="${image}"

get_param() {
  aws ssm get-parameter --region "$REGION" --name "$1" --with-decryption \
    --query Parameter.Value --output text
}

# Optional settings. Each one is added by you by hand (see DEPLOY.md). A missing one is just empty.
opt_param() { get_param "$1" 2>/dev/null || true; }

NEON_URL="$(opt_param /sa-tracker/database_url)"
NEON_DIRECT_URL="$(opt_param /sa-tracker/migration_database_url)"
ESP_TOKEN="$(opt_param /sa-tracker/esp_token)"
BREVO_API_KEY="$(opt_param /sa-tracker/brevo_api_key)"
MAIL_FROM="$(opt_param /sa-tracker/mail_from)"
BASE_URL="$(opt_param /sa-tracker/base_url)"
POLLER_ENABLED="$(opt_param /sa-tracker/poller_enabled)"
POLL_MINUTES="$(opt_param /sa-tracker/poll_minutes)"
VAPID_PUBLIC_KEY="$(opt_param /sa-tracker/vapid_public_key)"
VAPID_PRIVATE_KEY="$(opt_param /sa-tracker/vapid_private_key)"
VAPID_SUBJECT="$(opt_param /sa-tracker/vapid_subject)"
SECRET_KEY="$(get_param /sa-tracker/secret_key)"

if [ -z "$BASE_URL" ]; then
  # Fall back to the server's own public address (IMDSv2 needs a token first).
  IMDS_TOKEN="$(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')"
  BASE_URL="http://$(curl -s -H "X-aws-ec2-metadata-token: $IMDS_TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)"
fi

docker network inspect tracker >/dev/null 2>&1 || docker network create tracker
docker rm -f db app >/dev/null 2>&1 || true

if [ -n "$NEON_URL" ]; then
  # A hosted database (Neon) is set, so there is no database container on this server.
  DATABASE_URL="$NEON_URL"
  MIGRATION_DATABASE_URL="$NEON_DIRECT_URL"
else
  DB_PASSWORD="$(get_param /sa-tracker/db_password)"
  docker run -d --name db --network tracker --restart unless-stopped \
    -e POSTGRES_USER=tracker -e POSTGRES_PASSWORD="$DB_PASSWORD" -e POSTGRES_DB=tracker \
    -v /var/lib/sa-tracker-pg:/var/lib/postgresql/data \
    postgis/postgis:16-3.4
  until docker exec db pg_isready -U tracker -d tracker >/dev/null 2>&1; do sleep 2; done
  DATABASE_URL="postgresql+psycopg://tracker:$DB_PASSWORD@db:5432/tracker"
  MIGRATION_DATABASE_URL=""
fi

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker pull "$IMAGE"

# The values go into an env file that only root can read, not onto the command line.
ENV_FILE=/opt/sa-tracker/app.env
umask 077
# Only non-empty values are written, so an empty setting never overrides the app's own default.
: > "$ENV_FILE"
add_env() { if [ -n "$2" ]; then echo "$1=$2" >> "$ENV_FILE"; fi; }
add_env DATABASE_URL "$DATABASE_URL"
add_env MIGRATION_DATABASE_URL "$MIGRATION_DATABASE_URL"
add_env ESP_TOKEN "$ESP_TOKEN"
add_env BREVO_API_KEY "$BREVO_API_KEY"
add_env MAIL_FROM "$MAIL_FROM"
add_env BASE_URL "$BASE_URL"
add_env SECRET_KEY "$SECRET_KEY"
add_env POLLER_ENABLED "$POLLER_ENABLED"
add_env POLL_MINUTES "$POLL_MINUTES"
add_env VAPID_PUBLIC_KEY "$VAPID_PUBLIC_KEY"
add_env VAPID_PRIVATE_KEY "$VAPID_PRIVATE_KEY"
add_env VAPID_SUBJECT "$VAPID_SUBJECT"

docker run --rm --network tracker --env-file "$ENV_FILE" "$IMAGE" alembic upgrade head

docker run -d --name app --network tracker --restart unless-stopped -p 80:8000 \
  --env-file "$ENV_FILE" "$IMAGE"
SCRIPT
chmod 700 /opt/sa-tracker/start.sh

cat > /etc/systemd/system/sa-tracker.service <<'UNIT'
[Unit]
Description=SA Services Tracker (database and website)
After=docker.service network-online.target
Requires=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/opt/sa-tracker/start.sh

[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
# The first start fails until you push the Docker image. That is expected.
# After pushing, run: sudo systemctl restart sa-tracker
systemctl enable --now sa-tracker || true
