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

DB_PASSWORD="$(get_param /sa-tracker/db_password)"
# The ESP token is added by hand. If it is missing the site still starts without it.
ESP_TOKEN="$(get_param /sa-tracker/esp_token 2>/dev/null || true)"

docker network inspect tracker >/dev/null 2>&1 || docker network create tracker

docker rm -f db app >/dev/null 2>&1 || true

docker run -d --name db --network tracker --restart unless-stopped \
  -e POSTGRES_USER=tracker -e POSTGRES_PASSWORD="$DB_PASSWORD" -e POSTGRES_DB=tracker \
  -v /var/lib/sa-tracker-pg:/var/lib/postgresql/data \
  postgis/postgis:16-3.4

until docker exec db pg_isready -U tracker -d tracker >/dev/null 2>&1; do sleep 2; done

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY"
docker pull "$IMAGE"

DATABASE_URL="postgresql+psycopg://tracker:$DB_PASSWORD@db:5432/tracker"

docker run --rm --network tracker -e DATABASE_URL="$DATABASE_URL" "$IMAGE" alembic upgrade head

docker run -d --name app --network tracker --restart unless-stopped -p 80:8000 \
  -e DATABASE_URL="$DATABASE_URL" -e ESP_TOKEN="$ESP_TOKEN" "$IMAGE"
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
