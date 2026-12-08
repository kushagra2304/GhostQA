#!/usr/bin/env bash
# First-time setup on a fresh Debian/Ubuntu server (e.g. a Google Compute Engine VM).
#   (code copied by gcp-create-vm.sh, or: git clone <repo> && cd GhostQA/infra/deploy)
#   DASHBOARD_URL=https://ghostqa.vercel.app ./setup.sh
# API_DOMAIN defaults to <server-ip>.sslip.io, a free hostname that points at this server,
# so HTTPS works without buying a domain.
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi

if [ ! -f .env ]; then
  ip=$(curl -fsS https://api.ipify.org)
  rand() { head -c 32 /dev/urandom | base64 | tr -d '/+=' | head -c 40; }
  fernet=$(head -c 32 /dev/urandom | base64 | tr '/+' '_-')
  cat > .env <<ENV
API_DOMAIN=${API_DOMAIN:-${ip//./-}.sslip.io}
DASHBOARD_URL=${DASHBOARD_URL:?set DASHBOARD_URL, e.g. https://ghostqa.vercel.app}
POSTGRES_PASSWORD=$(rand)
S3_SECRET_KEY=$(rand)
GHOSTQA_SECRET=$(rand)
GHOSTQA_CREDENTIALS_KEY=$fernet
OPENROUTER_API_KEY=${OPENROUTER_API_KEY:-}
WORKERS=2
ENV
  chmod 600 .env
  echo "Wrote infra/deploy/.env (keep it secret; back it up: losing GHOSTQA_CREDENTIALS_KEY loses stored test-account passwords, GitHub tokens and users' OpenRouter keys)."
fi

sudo docker compose -f docker-compose.prod.yml up -d --build
. ./.env
echo "API: https://$API_DOMAIN/health   (the certificate can take a minute on first start)"
echo "Set NEXT_PUBLIC_API_URL=https://$API_DOMAIN on Vercel, then open $DASHBOARD_URL/demo"
